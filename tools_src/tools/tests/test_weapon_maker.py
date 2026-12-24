"""Tests for the Blackwing Weapon Maker (tools/weapon_build.py, weapontest_switch.py, weapon_maker.pyw logic).

    py -3.12 -m unittest tools/tests/test_weapon_maker.py -v      (from blackwing_bo7_prototype)

Quick tests read the real files only (nothing is written outside a temp folder). The sandbox test copies the workbench
weapon files + the two installed game files into a temp folder and runs real Save & Builds there (lupa + the real
gsc_bundle.py), with env BW_WEAPONMAKER_WORKBENCH / _KRONOS / _BACKUP pointing at the sandbox. The game is never touched.
acts.exe is a stand-in there (STAND_IN below: it writes a file and fails when a test asks for it), so the tests never start
the real one. BW_TEST_REAL_ACTS=1 takes the real acts.exe.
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
STAND_IN = '''import os, sys
a, out, bad = sys.argv[1:], sys.argv[sys.argv.index("-o") + 1], os.environ.get("BW_FAKE_ACTS_FAIL")
if "gscd" in a:
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "x.gscasm"), "w").write("ok")
    sys.exit(0)
src = next(x for x in a if x.lower().endswith(".gsc") and os.path.isfile(x))
text = open(src, encoding="utf-8").read()
if bad == "bundle" and "zm_bwb_" in os.path.basename(src) or bad == "script" and "gsc_bundle_" in src + out and "bw_wp_def" in text \
        or bad == "HALF_DONE" and bad in text:
    sys.exit("the stand-in fails, as asked")
open(out + ".gscc", "w").write("compiled %d" % len(text))
'''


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
                if dst.startswith(os.path.join(WB.WORKBENCH, "staged")):
                    continue                            # the workbench's own copy of the last build: other tools may be ahead of it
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
        self.root = tempfile.mkdtemp(prefix="wm")            # short names: the backups hold whole paths (Windows stops at 260 letters)
        self.wb = os.path.join(self.root, "wb")
        self.kr = os.path.join(self.root, "cod25", "kronos")
        self.bk = os.path.join(self.root, "b")
        game = {rel: dst for dst, rel in WB.targets()}      # the game's file comes last: the workbench copy starts equal to it
        for dst, rel in WB.targets():
            if dst.startswith(WB.WORKBENCH):
                to = os.path.join(self.wb, os.path.relpath(dst, WB.WORKBENCH))
            else:
                to = os.path.join(self.kr, os.path.relpath(dst, WB.KRONOS))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(game[rel], to)
        self.env = dict(os.environ, BW_WEAPONMAKER_WORKBENCH=self.wb, BW_WEAPONMAKER_KRONOS=self.kr, BW_WEAPONMAKER_BACKUP=self.bk)
        self.env.pop("BW_FAKE_ACTS_FAIL", None)
        if os.environ.get("BW_TEST_REAL_ACTS") != "1":
            fake = os.path.join(self.root, "acts_stand_in")
            os.makedirs(fake)
            with open(os.path.join(fake, "acts.py"), "w", encoding="utf-8") as fh:
                fh.write(STAND_IN)
            with open(os.path.join(fake, "acts.cmd"), "w", encoding="utf-8") as fh:
                fh.write('@"%s" -B "%%~dp0acts.py" %%*\n' % PY)
            self.env.update(BW_KRONOS_ROOT=self.root, BW_ACTS=os.path.join(fake, "acts.cmd"), BW_SKIP_LINK_CHECK="1")
            got = subprocess.run([PY, "-B", "-c", "import sys; sys.path.insert(0, %r); import weapon_build as W, gsc_bundle as G; "
                                  "print(W.ACTS); print(G.ACTS)" % TOOLS], capture_output=True, text=True, env=self.env).stdout.splitlines()
            if [x.strip() for x in got[:2]] != [self.env["BW_ACTS"]] * 2:
                self.fail("the stand-in for acts.exe is not used (%s): nothing was started" % got)
        self.src = os.path.join(self.kr, "mods", "blackwing_menu", "gsc_src")
        with open(os.path.join(self.src, "zm_blackwing_other.gsc"), "w", encoding="utf-8") as fh:
            fh.write("#namespace zm_blackwing_other;\nother_tool()\n{\n}\n")
        self.scripts = os.path.join(self.kr, "mods", "blackwing_menu", "scripts")
        os.makedirs(self.scripts)
        # the game as it is today: the scripts are packed
        r = subprocess.run([PY, "-B", os.path.join(TOOLS, "gsc_bundle.py"), "install"], capture_output=True, text=True, timeout=600,
                           env=dict(self.env, BW_GSCBUNDLE_KRONOS=self.kr, BW_GSCBUNDLE_WORKBENCH=self.wb, BW_BACKUPS=self.bk,
                                    BW_TESTALL_RUNNING="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.orig = {p: read(p) for p in self.files()}

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def files(self):
        out = []
        for root, _d, fs in os.walk(self.root):
            if root.startswith(self.bk) or os.sep + "stage" in root or "blackwing_weapontest" in root:
                continue
            out += [os.path.join(root, f) for f in fs if f not in ("weapon_maker_log.json", "pending.json", "state.json", "install.lock")
                    and "acts_stand_in" not in root and os.path.join("staged", "gsc_bundle") not in root]
        return sorted(out)

    def packed(self):
        return "".join(read(os.path.join(self.scripts, f)).decode("utf-8") for f in os.listdir(self.scripts) if f.endswith(".gsc"))

    def undo(self, **env):
        r = subprocess.run([PY, "-B", os.path.join(TOOLS, "weapon_build.py"), "undo"], capture_output=True, text=True,
                           env=dict(self.env, **env), timeout=600)
        return json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1][7:]), r.stdout

    def renamed(self, name):
        g = copy.deepcopy([x for x in WB.load_data(os.path.join(self.wb, "data", "weapons_map.json"))["guns"] if x["key"] == "ray_gun"][0])
        g["our_name"] = name
        return {"guns": {"ray_gun": g}}

    def build(self, pending, apply=True, pack=True, **env):
        pp = os.path.join(self.root, "pending.json")
        with open(pp, "w", encoding="utf-8") as fh:
            json.dump(pending, fh)
        cmd = [PY, os.path.join(TOOLS, "weapon_build.py"), "build", "--pending", pp, "--stage", os.path.join(self.root, "stage")]
        r = subprocess.run(cmd + (["--apply"] if apply else []) + (["--pack"] if apply and pack else []), capture_output=True, text=True, env=dict(self.env, **env), timeout=600)
        res = json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1][7:])
        return res, r.stdout

    def build_with(self, body, pending, *more, **env):
        """a Save & Build in which body changes weapon_build (W) first: what other programs do while it runs"""
        pp = os.path.join(self.root, "pending.json")
        with open(pp, "w", encoding="utf-8") as fh:
            json.dump(pending, fh)
        code = "import os, sys\nsys.path.insert(0, %r)\nimport weapon_build as W\n%s\nsys.exit(W.main(%r))" % (
            TOOLS, body, more and list(more) or ["build", "--pending", pp, "--stage", os.path.join(self.root, "stage"), "--apply", "--pack"])
        r = subprocess.run([PY, "-B", "-c", code], capture_output=True, text=True, env=dict(self.env, **env), timeout=600)
        got = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")]
        self.assertTrue(got, r.stdout + r.stderr)
        return json.loads(got[-1][7:]), r.stdout

    def changed_files(self):
        now = {p: read(p) for p in self.files()}
        return sorted(os.path.basename(p) for p in set(now) | set(self.orig) if now.get(p) != self.orig.get(p))

    OTHER = """
def pack():
    d = os.path.join(W.MOD, "gsc_src")
    with open(os.path.join(d, "zm_blackwing_new_from_other_tool.gsc"), "w") as fh: fh.write("new work")
    with open(os.path.join(d, "zm_blackwing_other.gsc"), "a") as fh: fh.write("// an edit by the other tool")
    with open(os.path.join(W.MOD, "scripts", "zm_bwb_theirs.gsc"), "w") as fh: fh.write("their bundle")
    if %r:
        with open(os.path.join(d, W.GSC_NAME), "a") as fh: fh.write("// box lists")
    return False, "BUNDLE FAILS"
W.pack_scripts = pack
"""

    def test_work_of_another_tool_is_not_wiped(self):
        res, out = self.build_with(self.OTHER % False, self.renamed("Never Seen"))
        self.assertFalse(res["ok"], out)
        self.assertEqual((res["back"], res["theirs"]), (True, []))
        self.assertEqual(self.changed_files(), ["zm_blackwing_new_from_other_tool.gsc", "zm_blackwing_other.gsc", "zm_bwb_theirs.gsc"])

    def test_our_file_changed_by_another_tool_is_left_alone(self):
        res, out = self.build_with(self.OTHER % True, self.renamed("Never Seen"))
        self.assertFalse(res["ok"], out)
        p = os.path.join(self.src, WB.GSC_NAME)
        self.assertEqual([os.path.normcase(x) for x in res["theirs"]], [os.path.normcase(p)])
        self.assertIn(b"// box lists", read(p))
        self.assertIn("left alone", out)
        self.assertNotIn("weapons_map.json", self.changed_files())
        self.assertNotIn(WB.LUA_NAME, self.changed_files())

    def test_bo7_got_the_new_script_all_the_same(self):
        """another tool packed our half-saved script while our own packing failed: the old one must be packed again"""
        res, out = self.build_with("""
real, n = W.pack_scripts, []
def pack():
    n.append(1)
    r = real()
    return (False, "ours fails") if len(n) == 1 else r
W.pack_scripts = pack
""", self.renamed("Never Seen"))
        self.assertFalse(res["ok"], out)
        self.assertIs(res["back"], True)
        self.assertIn("packing the scripts as they were before", out)
        self.assertNotIn("Never Seen", self.packed())
        self.assertEqual(self.changed_files(), [])

    def test_packed_but_not_our_script(self):
        """packing says yes, but BO7 does not have the script: never "installed\""""
        res, out = self.build_with("W.pack_scripts = lambda: (True, 'fine')", self.renamed("Never Seen"))
        self.assertFalse(res["ok"], out)
        self.assertIn("not in the packed scripts", " ".join(res["errors"]))
        self.assertNotIn("- INSTALLED", out)
        self.assertEqual(self.changed_files(), [])

    def test_window_closed_while_it_packs(self):
        for how in ("bundle", ""):
            pp = os.path.join(self.root, "pending.json")
            with open(pp, "w", encoding="utf-8") as fh:
                json.dump(self.renamed("Closed Early"), fh)
            p = subprocess.Popen([PY, "-B", os.path.join(TOOLS, "weapon_build.py"), "build", "--pending", pp, "--stage", os.path.join(self.root, "stage"),
                                  "--apply", "--pack"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(self.env, BW_FAKE_ACTS_FAIL=how))
            for ln in p.stdout:
                if "packing the scripts" in ln:
                    break
            else:
                self.fail("it never packed")
            p.stdout.close()
            self.assertEqual(p.wait(300), 1 if how else 0)
            if how:
                self.assertEqual(self.changed_files(), [])                 # put back, although nobody was there to read it
            else:
                self.assertIn("Closed Early", self.packed())
                self.assertTrue(os.path.isfile(os.path.join(self.wb, "data", "weapon_maker_log.json")))

    def test_a_broken_script_of_another_tool_stops_it(self):
        """before: "INSTALLED", and the feature of the other tool was gone"""
        p = os.path.join(self.src, "zm_blackwing_other.gsc")
        with open(p, "ab") as fh:
            fh.write(b"HALF_DONE\n")
        broken = read(p)
        self.orig[p] = broken
        res, out = self.build(self.renamed("Fine Gun"), BW_FAKE_ACTS_FAIL="HALF_DONE")
        self.assertFalse(res["ok"], out)
        self.assertIn("zm_blackwing_other.gsc is in the game now", " ".join(res["errors"]))
        self.assertIn("NOT INSTALLED - every file is as it was before", out)
        self.assertEqual(self.changed_files(), [])
        self.assertIn("other_tool()", self.packed())

    def test_copy_only_says_so(self):
        """Text Maker's call (no --pack): the packed scripts stay as they are, so its own undo is complete; never "installed\""""
        res, out = self.build(self.renamed("Text Maker Name"), pack=False)
        self.assertTrue(res["ok"] and res["late"], out)
        self.assertNotIn("- INSTALLED", out)
        self.assertIn("BO7 does not have the new weapon script yet", out)
        self.assertNotIn("Text Maker Name", self.packed())
        self.assertFalse([f for f in self.changed_files() if f.startswith("zm_bwb_")])
        res, out = self.build({})                                          # the Weapon Tool brings it in
        self.assertTrue(res["ok"] and res["packed"], out)
        self.assertIn("Text Maker Name", self.packed())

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
        # BO7 only reads scripts: the gun must be in the packed script, and only then the tool says installed
        self.assertIn("wm_test_blaster|Test Blaster|", self.packed())
        self.assertIn("ALL CHECKS PASSED - INSTALLED", out)
        self.assertTrue(res["packed"])
        self.assertNotIn("Drive zip", out)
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

    def test_a_failed_pack_puts_everything_back(self):
        for how, word in (("bundle", "packed for BO7"), ("script", "zm_blackwing_weapons.gsc is in the game now")):
            res, out = self.build(self.renamed("Never Seen"), BW_FAKE_ACTS_FAIL=how)
            self.assertFalse(res["ok"], out)
            self.assertFalse(res["applied"])
            self.assertIn(word, " ".join(res["errors"]))
            self.assertIn("NOT INSTALLED - every file is as it was before", out)
            self.assertIs(res["back"], True)
            self.assertEqual({p: read(p) for p in self.files()}, self.orig, how)
            self.assertNotIn("Never Seen", self.packed())
            self.assertFalse(os.path.isfile(os.path.join(self.wb, "data", "weapon_maker_log.json")))
            self.assertTrue(res["backup"].endswith("_put_back"))         # Undo does not offer it
        res, out = self.undo()
        self.assertFalse(res["ok"])
        self.assertIn("there is no Save & Build to undo", out)
        # the second try works
        res, out = self.build(self.renamed("Seen Now"))
        self.assertTrue(res["ok"], out)
        self.assertIn("Seen Now", self.packed())

    def test_saved_but_not_packed_is_repaired(self):
        """an old save that never reached the scripts folder: no change in the data, but the build packs it"""
        p = os.path.join(self.src, WB.GSC_NAME)
        b = os.path.join(self.scripts, "zm_bwb_makers2.gsc")
        b = b if os.path.isfile(b) else os.path.join(self.scripts, [f for f in os.listdir(self.scripts) if f.endswith(".gsc")][0])
        with open(b, "ab") as fh:
            fh.write(b"\n// ======== source: zm_blackwing_older.gsc ========\n")
        with open(b, "rb") as fh:
            old = fh.read().replace(b"bw_wp_test_main", b"bw_wp_older_main")
        with open(b, "wb") as fh:
            fh.write(old)
        res, out = self.build({})
        self.assertTrue(res["ok"] and res["packed"], out)
        self.assertEqual(res["changed"], [])
        self.assertIn("bw_wp_test_main", self.packed())
        self.assertTrue(os.path.isfile(p))

    def test_no_acts_no_change(self):
        if os.environ.get("BW_TEST_REAL_ACTS") == "1":
            self.skipTest("needs the stand-in")
        res, out = self.build(self.renamed("Never Seen"), BW_ACTS=os.path.join(self.root, "nothing.exe"))
        self.assertFalse(res["ok"])
        self.assertIn("acts.exe is missing", " ".join(res["errors"]))
        self.assertEqual({p: read(p) for p in self.files()}, self.orig)

    def test_half_a_sandbox_is_refused(self):
        env = dict(self.env)
        self.env.pop("BW_WEAPONMAKER_WORKBENCH")
        self.env["BW_WORKBENCH"] = self.wb
        try:
            why = subprocess.run([PY, "-B", "-c", "import sys; sys.path.insert(0, %r); import weapon_build as W; print(W.can_pack())" % TOOLS],
                                 capture_output=True, text=True, env=self.env).stdout
        finally:
            self.env = env
        self.assertIn("needs both", why)

    def test_undo(self):
        for n in ("First Name", "Second Name"):
            res, out = self.build(self.renamed(n))
            self.assertTrue(res["ok"], out)
        # packing fails: the second name stays
        now = {p: read(p) for p in self.files()}
        res, out = self.undo(BW_FAKE_ACTS_FAIL="bundle")
        self.assertFalse(res["ok"], out)
        self.assertEqual({p: read(p) for p in self.files()}, now)
        res, out = self.undo()
        self.assertTrue(res["ok"], out)
        self.assertIn("First Name", self.packed())
        self.assertNotIn("Second Name", self.packed())
        res, out = self.undo()                                          # and the one before it
        self.assertTrue(res["ok"], out)
        self.assertEqual({p: read(p) for p in self.files()}, self.orig)
        res, out = self.undo()
        self.assertFalse(res["ok"])
        # another tool saved the same script after our save: undo would wipe that
        res, out = self.build(self.renamed("Third Name"))
        self.assertTrue(res["ok"], out)
        with open(os.path.join(self.src, WB.GSC_NAME), "ab") as fh:
            fh.write(b"// box lists\r\n")
        res, out = self.undo()
        self.assertFalse(res["ok"])
        self.assertIn("changed again after the save of", out)
        self.assertIn("Third Name", self.packed())

    def without_script(self):
        """a game that never had the weapon script: not in gsc_src, not in the bundles"""
        os.remove(os.path.join(self.src, WB.GSC_NAME))
        r = subprocess.run([PY, "-B", os.path.join(TOOLS, "gsc_bundle.py"), "install"], capture_output=True, text=True, timeout=600,
                           env=dict(self.env, BW_GSCBUNDLE_KRONOS=self.kr, BW_GSCBUNDLE_WORKBENCH=self.wb, BW_BACKUPS=self.bk,
                                    BW_TESTALL_RUNNING="1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bw_wp_def", self.packed())
        self.orig = {p: read(p) for p in self.files()}

    def test_undo_of_the_first_save_takes_the_script_out_of_the_game(self):
        """the save made the script: Undo deletes it AND packs again, else BO7 keeps the guns while Undo says it is done"""
        self.without_script()
        res, out = self.build(self.renamed("First Ever"))
        self.assertTrue(res["ok"], out)
        self.assertIn("First Ever", self.packed())
        now = {p: read(p) for p in self.files()}
        res, out = self.build_with("W.pack_scripts = lambda: (False, 'BUNDLE FAILS')", {}, "undo")      # everything stays, script and guns
        self.assertFalse(res["ok"], out)
        self.assertEqual({p: read(p) for p in self.files()}, now)
        res, out = self.undo()
        self.assertTrue(res["ok"], out)
        self.assertNotIn("bw_wp_def", self.packed())
        self.assertEqual({p: read(p) for p in self.files()}, self.orig)

    def test_undo_of_the_first_save_never_says_done_while_bo7_has_the_guns(self):
        self.without_script()
        res, out = self.build(self.renamed("First Ever"))
        self.assertTrue(res["ok"], out)
        now = {p: read(p) for p in self.files()}
        res, out = self.build_with("W.pack_scripts = lambda: (True, 'fine')", {}, "undo")
        self.assertFalse(res["ok"], out)
        self.assertEqual({p: read(p) for p in self.files()}, now)

    def test_a_first_save_that_fails_leaves_no_guns_in_the_game(self):
        """another tool packed the new script while our own packing failed: with the script gone again the bundles must lose it too"""
        self.without_script()
        res, out = self.build_with("""
real, n = W.pack_scripts, []
def pack():
    n.append(1)
    r = real()
    return (False, "ours fails") if len(n) == 1 else r
W.pack_scripts = pack
""", self.renamed("Never Seen"))
        self.assertFalse(res["ok"], out)
        self.assertIs(res["back"], True)
        self.assertNotIn("bw_wp_def", self.packed())
        self.assertEqual(self.changed_files(), [])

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


class Undo(unittest.TestCase):
    """which backup may be taken back (stand-in folders, nothing is run)"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wm_un_")
        self.real = {k: getattr(WB, k) for k in ("BACKUP_ROOT", "MOD", "DATA_JSON", "REVIEW_MD", "WORKBENCH", "bo7_open", "SAVE_LOG")}
        WB.BACKUP_ROOT, WB.MOD, WB.WORKBENCH = (os.path.join(self.root, x) for x in ("bk", "mod", "wb"))
        WB.DATA_JSON, WB.REVIEW_MD = os.path.join(WB.WORKBENCH, "data", "a.json"), os.path.join(WB.WORKBENCH, "data", "b.md")
        for d, _r in WB.targets():
            os.makedirs(os.path.dirname(d), exist_ok=True)
            with open(d, "w") as fh:
                fh.write("now")

    def tearDown(self):
        for k, v in self.real.items():
            setattr(WB, k, v)
        shutil.rmtree(self.root, ignore_errors=True)

    def backup(self, name, files):
        d = os.path.join(WB.BACKUP_ROOT, name)
        os.makedirs(d)
        with open(os.path.join(d, "old"), "w") as fh:
            fh.write("then")
        with open(os.path.join(d, "RESTORE.txt"), "w") as fh:
            fh.write("a text\n" + json.dumps(files))

    def test_the_november_backup_is_not_offered(self):
        loose = os.path.join(WB.MOD, "scripts", WB.GSC_NAME)
        self.backup("1129_1341_weaponmaker", [{"file": loose, "backup": "old", "sha1": "x"}])
        self.assertIn("too old", WB.last_save()["why"])
        self.assertEqual(WB.undo([]), 1)
        self.assertFalse(os.path.exists(loose))
        # also with the hash, a file outside today's targets is refused
        os.makedirs(os.path.dirname(loose))
        shutil.copy(WB.DATA_JSON, loose)
        self.backup("1130_1341_weaponmaker", [{"file": loose, "backup": "old", "sha1_after": WB.sha(loose)}])
        self.assertIn("too old", WB.last_save()["why"])

    def test_full_date_and_hash(self):
        m = {"file": WB.DATA_JSON, "backup": "old", "sha1_after": WB.sha(WB.DATA_JSON), "when": "2026-12-23 14:05"}
        self.backup("1223_1405_weaponmaker", [m])
        self.assertEqual(WB.last_save()["when"], "23 December 2026, 14:05")
        with open(WB.DATA_JSON, "w") as fh:
            fh.write("saved again")
        self.assertIn("changed again after the save of 23 December 2026, 14:05", WB.last_save()["why"])

    def test_not_while_bo7_runs(self):
        m = {"file": WB.DATA_JSON, "backup": "old", "sha1_after": WB.sha(WB.DATA_JSON), "when": "2026-12-23 14:05"}
        self.backup("1223_1405_weaponmaker", [m])
        WB.bo7_open = lambda: ["cod25.exe"]
        was, res = read(WB.DATA_JSON), dict(WB.RESULT)
        try:
            WB.RESULT.update(errors=[], changed=[], backup=None)
            self.assertEqual(WB.undo([]), 1)
            WB.RESULT.update(errors=[], changed=[], backup=None)
            WB.apply(self.root, {})
            self.assertIn("BO7 is running", WB.RESULT["errors"][0])
        finally:
            WB.RESULT.clear()
            WB.RESULT.update(res)
        self.assertEqual(read(WB.DATA_JSON), was)
        self.assertEqual(os.listdir(WB.BACKUP_ROOT), ["1223_1405_weaponmaker"])


class Window(unittest.TestCase):
    """the Workbench page in a window that is not shown; every question is answered here, nothing is built"""

    def setUp(self):
        import importlib.machinery
        import importlib.util
        import tkinter as tk
        loader = importlib.machinery.SourceFileLoader("weapon_maker_test", os.path.join(TOOLS, "weapon_maker.pyw"))
        spec = importlib.util.spec_from_loader("weapon_maker_test", loader)
        self.M = importlib.util.module_from_spec(spec)
        loader.exec_module(self.M)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest("no Tk: %s" % e)
        self.root.withdraw()
        self.said = []
        for n in ("showinfo", "showwarning", "showerror"):
            setattr(self.M.messagebox, n, lambda *a, **k: self.said.append(a[1]))
        self.M.messagebox.askyesno = lambda *a, **k: self.said.append(a[1]) or True
        self.M.App._find_py = lambda s: None
        self.opened = []
        page = tk.Frame(self.root)
        page.pack(fill="both", expand=True)
        self.real_open, self.real_wait = WB.bo7_open, WB.not_in_game
        self.app = self.M.App(self.root, page, lambda: self.opened.append(1))

    def tearDown(self):
        WB.bo7_open, WB.not_in_game = self.real_open, self.real_wait
        self.root.destroy()

    def words(self, w):
        out = []
        for c in w.winfo_children():
            try:
                out.append((str(c.cget("text")), c))
            except Exception:  # noqa: BLE001 - a frame has no text
                pass
            out += self.words(c)
        return out

    def test_the_armory_is_named(self):
        w = self.words(self.app.parent)
        self.assertTrue(any("BO3 guns are in the Armory" in t for t, _c in w))
        next(c for t, c in w if t == "Open the Armory").invoke()
        self.assertEqual(self.opened, [1])
        for f in ("weapon_maker.pyw", "weapon_build.py"):
            self.assertNotIn(b"cannot load new", read(os.path.join(TOOLS, f)))

    def test_not_while_bo7_runs(self):
        app = self.app
        ran = []
        app.runner.start = lambda *a, **k: ran.append(a)
        app.data["guns"][0]["our_name"] = "X"
        WB.bo7_open = lambda: ["cod25.exe"]
        app.save_build()
        app.restore_backup()
        self.assertEqual(ran, [])
        self.assertEqual(len([s for s in self.said if "Close BO7 first" in s]), 2)

    def test_tabs_need_the_room_and_keep_their_mark(self):
        app = self.app
        self.assertGreaterEqual(app.nb.bind("<<NotebookTabChanged>>").count("if {"), 2, "the row of tabs lost its handler")
        for key in app.gtt.tabs:
            app.gtt.select(key)
            app.on_tab()
            self.assertEqual(app.left.winfo_manager(), "")
        app.nb.select(app.tab_gun)
        app.on_tab()
        self.assertEqual(app.left.winfo_manager(), "pack")

    def test_box_weights_say_when_they_count(self):
        app, C = self.app, self.M.GTT.C
        key = [g for g in app.data["guns"] if WB.give_able(g) and not WB.is_star_wars(g)][0]["key"]
        real = C.LISTS_JSON
        try:
            C.LISTS_JSON = os.path.join(TOOLS, "no_such_file.json")
            app.select(key)
            self.assertIn("only while 'Star Wars Guns' is ON", app.box_l.cget("text"))
            self.assertEqual(str(app.sw_spin.cget("state")), "normal")
            C.LISTS_JSON = os.path.join(TOOLS, "weapon_build.py")        # any file: "there are saved lists"
            app.nb.select(app.tab_gun)
            app.on_tab()
            self.assertIn("Set in the Mystery Box tab", app.box_l.cget("text"))
            self.assertEqual(str(app.sw_spin.cget("state")), "disabled")
            self.assertEqual(str(app.hv_spin.cget("state")), "disabled")
        finally:
            C.LISTS_JSON = real

    def test_a_new_gun_is_on_the_other_tabs(self):
        g, C = self.app.gtt, self.M.GTT.C
        g.gt["wall"]["kino"] = [{"gun": "box_e11", "price": 1, "pos": [0, 0, 0], "yaw": 0, "glow": "none"}]      # unsaved work stays
        real = C.weapons_data
        d = copy.deepcopy(self.app.data)
        d["guns"].append(WB.new_gun(d, "Brand New", ["sat_ar_kite"], "cl1", box_sw=3))
        WB.recompute(d)
        try:
            C.weapons_data = lambda: d
            self.app.after_build()
        finally:
            C.weapons_data = real
        self.assertIn("wm_brand_new", g.gun_t.get_children())
        for cb in (g.wall_spots.gun_cbs[0], g.pg_cb, g.rg_cb):
            self.assertTrue(any("wm_brand_new" in v for v in cb.cget("values")))
        self.assertIs(g.wall_spots.cat, g.cat)
        self.assertEqual(g.gt["wall"]["kino"][0]["gun"], "box_e11")

    def test_words_after_a_build(self):
        w = self.app.why_not
        self.assertIn("left alone", w("Save & Build", {"errors": ["x"], "back": True, "theirs": ["C:/a"]}))
        self.assertIn("every file is as it was before", w("Save & Build", {"errors": ["x"], "back": True}))
        self.assertIn("could NOT be put back", w("Save & Build", {"errors": ["x"], "back": ["C:/a"], "backup": "D:/b"}))
        self.assertIn("nothing was copied", w("Save & Build", {"errors": ["x"]}))
        self.assertIn("not sure", w("Save & Build", {}))

    def start_a_save(self):
        """presses Save & Build without a real build; returns what the window does when the answer comes"""
        app, started = self.app, []
        app.runner.busy, app.runner.job = False, None
        app.py312, app.is_bo3 = [PY], lambda: False
        WB.bo7_open = lambda: []
        self.M.CACHE = tempfile.mkdtemp(prefix="wm_pend_")
        self.addCleanup(shutil.rmtree, self.M.CACHE, True)

        def start(cmd, on_line, on_done, cwd=None, job=None):
            started.append(cmd)
            app.runner.busy, app.runner.job = True, job

            def answer(res):
                app.runner.busy, app.runner.job = False, None
                on_done(0, ["RESULT " + json.dumps(res)])
            started.append(answer)
        app.runner.start = start
        app.check_ok, app.check_sig = True, app.sig()
        app.save_build()
        self.assertEqual(started[0][-2:], ["--apply", "--pack"])
        return started[1]

    def test_changes_during_a_save_are_kept(self):
        app = self.app
        a, b = [g["key"] for g in app.data["guns"] if WB.give_able(g)][:2]
        app.gun(a)["our_name"] = "Saved Gun"
        app.changed()
        answer = self.start_a_save()
        saved = copy.deepcopy(app.data)                                     # what the build writes
        app.gun(b)["our_name"] = "Typed Meanwhile"
        x = WB.new_gun(app.data, "Made Meanwhile", ["sat_ar_kite"], "cl1")
        app.data["guns"].append(x)
        real, WB.load_data = WB.load_data, lambda path=None: copy.deepcopy(saved)
        real_cat, self.M.GTT.C.catalog = self.M.GTT.C.catalog, lambda *a: dict(app.gtt.cat)
        try:
            answer({"ok": True, "applied": True, "packed": True, "changed": ["f"], "warnings": []})
            self.assertEqual(app.gun(a)["our_name"], "Saved Gun")
            self.assertEqual(app.gun(b)["our_name"], "Typed Meanwhile")
            self.assertEqual(app.changed_keys(), {b, x["key"]})
            self.assertTrue(any("in the meantime is still in the window" in s for s in self.said))
            self.assertTrue(any("Give Saved Gun in the next match" in s for s in self.said))
            app.do_undo()                                                   # and they can be dropped
            self.assertEqual(app.n_changes(), 0)
            # nothing changed meanwhile: nothing is left over
            app.gun(a)["our_name"] = "Again"
            answer = self.start_a_save()
            saved = copy.deepcopy(app.data)
            del self.said[:]
            answer({"ok": True, "applied": True, "packed": True, "changed": ["f"], "warnings": []})
            self.assertEqual((app.n_changes(), app.undo), (0, []))
            self.assertFalse(any("in the meantime" in s for s in self.said))
        finally:
            WB.load_data, self.M.GTT.C.catalog = real, real_cat

    def test_a_ladder_changed_and_a_gun_removed_during_a_save(self):
        app = self.app
        x = WB.new_gun(app.data, "Goes Away", ["sat_ar_kite"], "cl1")
        app.data["guns"].append(x)
        WB.recompute(app.data)
        was, saved = app.on_screen(), copy.deepcopy(app.data)
        app.data["guns"].remove(x)
        gg = WB.gauntlet_of(app.data)
        gg[0], gg[1] = gg[1], gg[0]
        WB.set_gauntlet_where(app.data, gg)
        WB.recompute(app.data)
        want = json.dumps(app.data)
        real, WB.load_data = WB.load_data, lambda path=None: copy.deepcopy(saved)
        try:
            self.assertTrue(app.after_build(was))
            self.assertEqual(json.dumps(app.data), want)
            self.assertFalse(app.after_build(app.on_screen()))
        finally:
            WB.load_data = real

    def test_closing_while_it_saves(self):
        app, closed, answers = self.app, [], []
        app.root = type("R", (), {"destroy": lambda s: closed.append(1), "after": lambda s, *a: None})()
        self.M.messagebox.askyesno = lambda *a, **k: self.said.append(a[1]) or answers.pop(0)
        app.gun(app.cur)["our_name"] = "New Name"
        self.start_a_save()
        answers[:] = [False]
        app.on_close()
        self.assertEqual(closed, [])
        self.assertIn("Save & Build is still running", self.said[-1])
        answers[:] = [True]                                                 # only that one question: the change IS being saved
        app.on_close()
        self.assertEqual((closed, answers), ([1], []))
        app.gun(app.cur)["our_name"] = "Newer Name"
        answers[:] = [True, False]
        app.on_close()
        self.assertEqual(closed, [1])
        self.assertIn("lose them", self.said[-1])
        app.runner.busy, app.runner.job = False, None
        app.gtt.installing = True                                           # runs inside the window: closing would cut it off
        app.on_close()
        self.assertEqual(closed, [1])
        self.assertIn("still running", self.said[-1])

    def test_two_saves_never_at_once(self):
        app = self.app
        app.gun(app.cur)["our_name"] = "New Name"
        app.gtt.installing = True
        del self.said[:]
        app.py312, app.check_ok, app.check_sig = [PY], True, app.sig()
        app.is_bo3, WB.bo7_open = lambda: False, lambda: []
        app.runner.start = lambda *a, **k: self.fail("it started")
        app.save_build()
        app.restore_backup()
        self.assertEqual(len([s for s in self.said if "Rarity / Armory tabs is still running" in s]), 2)
        app.gtt.installing = False
        app.runner.job = "Save & Build"
        real, self.M.GTT.G.build = self.M.GTT.G.build, lambda **k: self.fail("it started")
        try:
            app.gtt.do_build("BO7", True)
        finally:
            self.M.GTT.G.build = real
        self.assertFalse(app.gtt.busy)
        self.assertIn("still running on the Weapon page", self.said[-1])

    def test_box_changes_during_a_save_stay_unsaved(self):
        g, GTT = self.app.gtt, self.M.GTT
        got, jobs = [], []
        real = GTT.G.build, GTT.C.bo7_running, GTT.threading.Thread

        class Later:
            def __init__(self, target, daemon=True):
                jobs.append(target)

            def start(self):
                pass
        GTT.G.build = lambda **k: got.append(k) or {"ok": True, "applied": k["install"], "warnings": []}
        GTT.C.bo7_running, GTT.threading.Thread = lambda: [], Later

        def finish():
            jobs.pop()()
            for t in g.tabs.values():
                while not t.logbox.q.empty():
                    k, v = t.logbox.q.get_nowait()
                    v() if k == "call" else None
        try:
            g.suggested, g.lists = False, GTT.C.default_lists(g.cat)
            g.show_map("all")
            g.select("box")
            g.on_keep("70")
            g.do_build("BO7", True)
            self.assertTrue(g.installing)
            g.on_keep("20")
            finish()
            self.assertEqual(got[-1]["lists"]["maps"]["all"]["keep_bo7_pct"], 70)
            self.assertTrue(g.dirty and g.lists_changed)
            self.assertFalse(g.installing or g.busy)
            self.assertIn("NOT saved yet", g.tabs["box"].logbox.t.get("1.0", "end"))
            g.do_build("BO7", True)                                         # the second press saves it
            finish()
            self.assertEqual(got[-1]["lists"]["maps"]["all"]["keep_bo7_pct"], 20)
            self.assertFalse(g.dirty or g.lists_changed)
            # another page: the box is not touched by it, a Pack-a-Punch change during the save counts too
            g.do_build("BO7", True)
            g.gt["pap"]["default"]["cost"][0] += 10
            g.mark()
            finish()
            self.assertIsNone(got[-1]["lists"])
            self.assertTrue(g.dirty)
            self.assertFalse(g.lists_changed)
        finally:
            GTT.G.build, GTT.C.bo7_running, GTT.threading.Thread = real

    def test_suggested_lists_never_go_in_unasked(self):
        g, M = self.app.gtt, self.M
        got, asked, answer = [], [], [None]
        GTT = M.GTT
        real = GTT.G.build, GTT.C.bo7_running, GTT.threading.Thread

        class Now:                                      # the work runs at once
            def __init__(self, target, daemon=True):
                self.run = target

            def start(self):
                self.run()
        GTT.G.build = lambda **k: got.append(k) or {"ok": True, "applied": k["install"], "warnings": []}
        GTT.C.bo7_running = lambda: []
        GTT.messagebox.askyesnocancel = lambda *a, **k: asked.append(a[1]) or answer[0]
        GTT.threading.Thread = Now

        def build(install=True):
            del got[:], asked[:]
            g.do_build("BO7", install)
            for t in g.tabs.values():                   # what the worker left for the window
                while not t.logbox.q.empty():
                    k, v = t.logbox.q.get_nowait()
                    v() if k == "call" else None
            return got[0]["lists"] if got else "nothing"
        try:
            g.suggested, g.lists_changed, g.lists = True, False, GTT.C.default_lists(g.cat)
            for m in ("mustafar", "harvest", "all"):
                g.show_map(m)                           # looking is not a change
            self.assertFalse(g.lists_changed)
            for key in ("wall", "pap", "rarity", "armory"):
                g.select(key)
                self.assertIsNone(build())
                self.assertEqual(asked, [])
                self.assertTrue(g.suggested)            # the next save must not put them in either
            g.select("box")
            self.assertEqual(build(), "nothing")        # Cancel
            self.assertIn("only our suggestion", asked[0])
            answer[0] = False
            self.assertIsNone(build())
            g.keep_s.set(70)
            g.on_keep("70")
            self.assertTrue(g.lists_changed)
            g.select("pap")
            self.assertIsNone(build())                  # a change + No: still asked, still not in, still marked as not saved
            self.assertEqual(len(asked), 1)
            self.assertTrue(g.dirty)
            answer[0] = True
            self.assertEqual(build()["maps"]["all"]["keep_bo7_pct"], 70)
            self.assertFalse(g.dirty or g.suggested or g.lists_changed)
            self.assertIsNone(build())                  # saved now: only a change on the box page writes them again
            self.assertEqual(asked, [])
        finally:
            GTT.G.build, GTT.C.bo7_running, GTT.threading.Thread = real


if __name__ == "__main__":
    unittest.main()
