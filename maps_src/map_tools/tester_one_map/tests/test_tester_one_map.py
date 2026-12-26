"""Tests for tester_one_map.py + its patches (overnight_tester, bo7_test_runner).

All fixtures are synthetic, built in a temp dir: a fake Kronos tree (mods.json,
custom_scripts, enabled/disabled/unlisted mods, a whole 11-pack bundle installed
in mods, staging single packs). The 10 real pack keys come from the public repo
data/maps (imp_blackwing, imp_giant_fb, imp_harvest, imp_mustafar,
imp_mustafar_m, imp_naboo_temple, imp_swbf_dea1, imp_swbf_mus1, imp_swbf_tan1,
imp_tantive); the 11th pack is synthetic ("imp_synth_extra") and labelled so.
Real repo modules (gsc_bundle, map_script_budget, bo7_test_runner,
overnight_tester, map_import) are imported from the sparse checkout in
scratch/repo -- set REPO_TOOLS to that tools dir, or pass it on the command
line. Nothing here launches BO7, touches a real Kronos, or edits the repo.

Run:  python3 tests/test_tester_one_map.py [--repo-tools DIR]
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

REPO_TOOLS = None
for a in sys.argv[1:]:
    if a.startswith("--repo-tools="):
        REPO_TOOLS = a[1:].split("=", 1)[1]
if REPO_TOOLS is None:
    REPO_TOOLS = os.path.join(ROOT, "scratch", "repo", "tools_src", "tools")

# The 10 real pack keys from the public repo data/maps (grounded 2026-12-01).
REAL_KEYS = ["imp_blackwing", "imp_giant_fb", "imp_harvest", "imp_mustafar", "imp_mustafar_m",
             "imp_naboo_temple", "imp_swbf_dea1", "imp_swbf_mus1", "imp_swbf_tan1", "imp_tantive"]
REAL_HOSTS = {"imp_blackwing": "zm_sat_hornet", "imp_giant_fb": "zm_sat_firefly",
              "imp_harvest": "zm_sat_hornet", "imp_mustafar": "zm_sat_firefly",
              "imp_mustafar_m": "zm_sat_mantis", "imp_naboo_temple": "zm_sat_mantis",
              "imp_swbf_dea1": "zm_sat_ruby", "imp_swbf_mus1": "zm_sat_firefly",
              "imp_swbf_tan1": "zm_sat_ruby", "imp_tantive": "zm_sat_mantis"}
SYNTH_KEY = "imp_synth_extra"          # synthetic 11th pack, labelled so
ALL_KEYS = REAL_KEYS + [SYNTH_KEY]


def _write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _gsc(path):
    _write(path, "// synthetic test script\n")


class FakeKronos:
    """A fake Kronos + staging + workbench tree. Counts are chosen so the
    whole-bundle install is OVER the cap while one map fits easily."""

    # live scripts that are NOT import packs: custom 2 + menu 5 + some_mod 5
    # + unlisted 2 = 14. Bundle parts = 6 -> whole bundle 20 (fits here);
    # the OVER case is built by adding N extra enabled-mod scripts.
    def __init__(self, base, extra_mod_scripts=0):
        self.base = base
        self.kronos = os.path.join(base, "kronos")
        self.staging = os.path.join(base, "staging")
        self.workbench = os.path.join(base, "workbench")
        self.mods = os.path.join(self.kronos, "mods")
        self.compile_dir = os.path.join(base, "compile")
        os.environ["BO3BO7_COMPILE_DIR"] = self.compile_dir
        _write(os.path.join(self.kronos, "mods.json"),
               json.dumps({"enabled": {"blackwing_menu": True, "some_mod": True,
                                       "disabled_mod": False}}))
        for f in ("cs1.gsc", "cs2.gsc"):
            _gsc(os.path.join(self.kronos, "custom_scripts", f))
        for i in range(5):
            _gsc(os.path.join(self.mods, "blackwing_menu", "scripts", "zm_bwb_%d.gsc" % i))
        for f in ("a.gsc", "b.gsc", "c.gsc", "d.gscc", "twin.gsc", "twin.gscc"):
            _gsc(os.path.join(self.mods, "some_mod", "scripts", f))
        for i in range(4):      # disabled mod: must never count
            _gsc(os.path.join(self.mods, "disabled_mod", "scripts", "x%d.gsc" % i))
        for i in range(2):      # unlisted in mods.json: ON by Kronos' rule
            _gsc(os.path.join(self.mods, "unlisted_mod", "scripts", "u%d.gsc" % i))
        for i in range(extra_mod_scripts):
            _gsc(os.path.join(self.mods, "extra_mod", "scripts", "e%03d.gsc" % i))
        # whole bundle, live in mods (the old all-11 install) + staging copy
        for root in (os.path.join(self.mods, "blackwing_import_maps"),
                     os.path.join(self.staging, "mods", "blackwing_import_maps")):
            for i in range(6):
                _gsc(os.path.join(root, "scripts", "zm_blackwing_import_maps_%d.gsc" % (i + 1)))
        packs = []
        for key in ALL_KEYS:
            host = REAL_HOSTS.get(key, "zm_sat_firefly")
            proj = os.path.join(self.workbench, "data", "maps", key + ".json")
            _write(proj, json.dumps({"map": key, "title": "Test " + key, "bo7map": host,
                                     "budget": {"cap": 820, "base": 503}}))
            packs.append({"key": key, "title": "Test " + key, "bo7map": host,
                          "bo7_title": host, "project": proj})
            name = "blackwing_import_" + key.replace("imp_", "", 1)
            _gsc(os.path.join(self.staging, "mods", name, "scripts",
                              "zm_blackwing_import_%s.gsc" % key))
            _write(os.path.join(self.staging, "mods", name, "mod.json"), "{}")
            _gsc(os.path.join(self.compile_dir, "zm_blackwing_import_%s.gscc" % key))
        _write(os.path.join(self.staging, "mods", "blackwing_import_maps", "bundle.json"),
               json.dumps({"made": "test", "packs": packs}))
        # click script + safety list for the runner dry run (copies of the real ones)
        real_auto = os.path.join(REPO_TOOLS, "..", "data", "autotest")
        os.makedirs(os.path.join(self.workbench, "data", "autotest"), exist_ok=True)
        for f in ("pack_match.json", "safety.json", "points.json"):
            src = os.path.join(real_auto, f)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(self.workbench, "data", "autotest", f))
        # compile-check result for the whole-bundle script (bundle plans need it)
        _gsc(os.path.join(self.compile_dir, "zm_blackwing_import_maps.gscc"))
        self.bundle_dir = os.path.join(self.staging, "mods", "blackwing_import_maps")

    def other_scripts(self):
        """Live non-import scripts (what the gate counts besides the candidate)."""
        return 2 + 5 + 5 + 2  # custom + menu + some_mod + unlisted


def patch_bw_paths(fake):
    """Point the repo modules' bw_paths at the fake tree (before importing them)."""
    sys.path.insert(0, REPO_TOOLS)
    import bw_paths
    bw_paths.kronos = lambda: fake.kronos
    bw_paths.cod25 = lambda: os.path.join(fake.base, "cod25")
    bw_paths.kronos_mods = lambda: fake.mods
    bw_paths.staging = lambda: fake.staging
    bw_paths.backups = lambda: os.path.join(fake.base, "backups")
    bw_paths.logs = lambda: os.path.join(fake.base, "logs")
    bw_paths.kronos_root = lambda: fake.base
    bw_paths.workbench = lambda: fake.workbench
    return bw_paths


class TestSlotGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="tom_test_")
        cls.fake = FakeKronos(cls.tmp)
        cls.bw = patch_bw_paths(cls.fake)
        import tester_one_map as TOM
        cls.TOM = TOM

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_fallback_counter_matches_gsc_bundle(self):
        import gsc_bundle as GB
        mine = self.TOM.count_scripts(self.fake.kronos)
        real = GB.load_order(self.fake.kronos)
        self.assertEqual([(s, f) for s, f, _ in mine], [(s, f) for s, f, _ in real],
                         "fallback counter must match gsc_bundle.load_order exactly")
        # 14 non-import + 6 bundle parts = 20 live
        self.assertEqual(len(mine), 20)
        # disabled mod never counted; unlisted mod counted (ON by Kronos' rule)
        self.assertFalse(any(s == "disabled_mod" for s, _f, _ in mine))
        self.assertEqual(sum(1 for s, _f, _ in mine if s == "unlisted_mod"), 2)
        # .gsc with a same-name .gscc twin counts once
        self.assertEqual(sum(1 for s, f, _ in mine if f == "twin.gsc"), 0)
        self.assertEqual(sum(1 for s, f, _ in mine if f == "twin.gscc"), 1)

    def test_gate_one_map_ok_whole_bundle_counts(self):
        # The overnight flow parks the whole bundle before map 1; mirror it.
        self.TOM.park_imports(self.fake.kronos, log=lambda s: None)
        # live now = 14 others; one map replaces the imports
        g = self.TOM.slot_gate(self.fake.kronos,
                               [os.path.join(self.fake.staging, "mods", "blackwing_import_harvest")],
                               replace_imports=False, log=lambda s: None)
        self.assertEqual(g["live"], 14)
        self.assertEqual(g["total"], 15)          # 14 others + 1 pack
        self.assertEqual(g["status"], "OK")

    def test_gate_bundle_over_refuses(self):
        # 45 extra enabled-mod scripts: others 14+45=59, bundle parts 6 -> 65 OVER
        tmp = tempfile.mkdtemp(prefix="tom_over_")
        try:
            fake = FakeKronos(tmp, extra_mod_scripts=45)
            g = self.TOM.slot_gate(fake.kronos, [fake.bundle_dir],
                                   replace_imports=True, log=lambda s: None)
            self.assertEqual(g["total"], 65)
            self.assertEqual(g["status"], "OVER")
            self.assertEqual(g["headroom"], -1)
            # the same tree, one map at a time (bundle parked first, as the
            # overnight flow does): 59 + 1 = 60 OK
            self.TOM.park_imports(fake.kronos, log=lambda s: None)
            g1 = self.TOM.slot_gate(
                fake.kronos, [os.path.join(fake.staging, "mods", "blackwing_import_harvest")],
                replace_imports=False, log=lambda s: None)
            self.assertEqual(g1["total"], 60)
            self.assertEqual(g1["status"], "OK")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_gate_at_cap(self):
        tmp = tempfile.mkdtemp(prefix="tom_cap_")
        try:
            fake = FakeKronos(tmp, extra_mod_scripts=49)   # others 63
            self.TOM.park_imports(fake.kronos, log=lambda s: None)
            g = self.TOM.slot_gate(
                fake.kronos, [os.path.join(fake.staging, "mods", "blackwing_import_harvest")],
                replace_imports=False, log=lambda s: None)
            self.assertEqual(g["total"], 64)
            self.assertEqual(g["status"], "AT CAP")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_check_bundle_before_after(self):
        tmp = tempfile.mkdtemp(prefix="tom_chk_")
        try:
            fake = FakeKronos(tmp, extra_mod_scripts=45)
            ok, rows = self.TOM.check_bundle(fake.bundle_dir, fake.kronos, log=lambda s: None)
            self.assertTrue(ok, "every one-map install must fit even when the bundle does not")
            self.assertEqual(len(rows), 11)
            for r in rows:
                self.assertTrue(r["built"])
                self.assertEqual(r["one_map_total"], 60)
                self.assertEqual(r["one_map_status"], "OK")
                self.assertEqual(r["bundle_total"], 65)
                self.assertEqual(r["bundle_status"], "OVER")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_park_and_verify(self):
        tmp = tempfile.mkdtemp(prefix="tom_park_")
        try:
            fake = FakeKronos(tmp)
            # a stray single pack live too (the old tester left it there)
            os.makedirs(os.path.join(fake.mods, "blackwing_import_harvest", "scripts"))
            _gsc(os.path.join(fake.mods, "blackwing_import_harvest", "scripts",
                              "zm_blackwing_import_imp_harvest.gsc"))
            removed = self.TOM.park_imports(fake.kronos, log=lambda s: None)
            self.assertEqual(removed, ["blackwing_import_harvest", "blackwing_import_maps"])
            self.assertFalse(os.path.isdir(os.path.join(fake.mods, "blackwing_import_maps")))
            self.assertTrue(os.path.isdir(os.path.join(fake.mods, "blackwing_menu")),
                            "the menu mod must never be parked")
            ok, found = self.TOM.verify_only_one_installed(fake.mods, None, log=lambda s: None)
            self.assertTrue(ok)
            self.assertEqual(found, [])
            ok, found = self.TOM.verify_only_one_installed(
                fake.mods, "blackwing_import_harvest", log=lambda s: None)
            self.assertFalse(ok)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_one_map_plan_is_a_project_plan(self):
        import map_import as MI
        MI.STAGING = os.path.join(self.fake.staging, "mods")
        MI.M.KRONOS = self.fake.kronos
        plan = self.TOM.one_map_plan(self.fake.bundle_dir, "imp_harvest")
        self.assertEqual(plan["kind"], "project")
        self.assertEqual(plan["key"], "imp_harvest")
        self.assertTrue(plan["one_map"])
        self.assertEqual(plan["scripts"], ["zm_blackwing_import_imp_harvest.gsc"])
        self.assertEqual(plan["live"], [os.path.join(self.fake.kronos, "mods",
                                                     "blackwing_import_harvest")])

    def test_one_map_plan_refuses_unbuilt_pack(self):
        shutil.rmtree(os.path.join(self.fake.staging, "mods", "blackwing_import_giant_fb",
                                   "scripts"))
        try:
            with self.assertRaises(SystemExit) as cm:
                self.TOM.one_map_plan(self.fake.bundle_dir, "imp_giant_fb")
            self.assertIn("build the pack first", str(cm.exception))
        finally:
            os.makedirs(os.path.join(self.fake.staging, "mods", "blackwing_import_giant_fb",
                                     "scripts"))
            _gsc(os.path.join(self.fake.staging, "mods", "blackwing_import_giant_fb", "scripts",
                              "zm_blackwing_import_imp_giant_fb.gsc"))


class TestPatchedRunner(unittest.TestCase):
    """The patched bo7_test_runner preflight + patched overnight config/run."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="tom_run_")
        cls.fake = FakeKronos(cls.tmp, extra_mod_scripts=45)   # others 59
        cls.bw = patch_bw_paths(cls.fake)
        sys.path.insert(0, os.path.join(ROOT, "patched"))
        import tester_one_map as TOM
        cls.TOM = TOM
        import map_import as MI
        MI.STAGING = os.path.join(cls.fake.staging, "mods")
        MI.M.KRONOS = cls.fake.kronos
        import auto_tester_core as C
        C.SCRIPTS_DIR = os.path.join(cls.fake.workbench, "data", "autotest")
        # The repo modules above push REPO_TOOLS to the front of sys.path on
        # import; put patched/ first again and re-import the patched files so
        # this class really exercises the patches, not cached pristine ones.
        sys.path.insert(0, os.path.join(ROOT, "patched"))
        for _m in ("bo7_test_runner", "overnight_tester"):
            sys.modules.pop(_m, None)
        import bo7_test_runner as TR
        import overnight_tester as OT
        TR.HELPERS = os.path.join(REPO_TOOLS, "test_runner")
        cls.TR, cls.OT, cls.C = TR, OT, C

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_config_install_default_and_validation(self):
        self.assertEqual(self.OT.config({})["install"], "one")
        self.assertEqual(self.OT.config({"install": "bundle"})["install"], "bundle")
        with self.assertRaises(ValueError):
            self.OT.config({"install": "all"})

    def test_preflight_refuses_bundle_plan_but_passes_one_map(self):
        # bundle plan: 6 parts + 59 others = 65 OVER -> preflight FAIL
        bplan = self.TR.make_plan(bundle="maps", key="imp_harvest")
        ok_b, checks_b = self.TR.preflight(bplan, log=lambda s: None)
        self.assertFalse(ok_b, "bundle preflight must fail at 65 of 64")
        fails = [t for lv, t in checks_b if lv == "fail"]
        self.assertTrue(any("OVER THE CAP" in t for t in fails), fails)
        self.assertTrue(any("one map at a time" in t for t in fails), fails)
        # one-map plan: 59 + 1 = 60 OK -> preflight passes the gate. The plan
        # carries park_first (what run_maps sets): the live bundle is parked
        # before install, so the gate models the post-park state.
        pplan = self.TR.make_plan(
            project=os.path.join(self.fake.workbench, "data", "maps", "imp_harvest.json"))
        pplan["park_first"] = ["blackwing_import_maps"]
        ok_p, checks_p = self.TR.preflight(pplan, log=lambda s: None)
        gate = [t for lv, t in checks_p if "script cap" in t]
        self.assertEqual(len(gate), 1)
        self.assertIn("60 of 64", gate[0])
        self.assertTrue(ok_p, [c for c in checks_p if c[0] == "fail"])

    def test_overnight_dry_run_walks_all_11_one_map_at_a_time(self):
        # Park the live bundle first (the patched run would do it in real mode;
        # dry-run only logs it). Dry run must not change mods.
        before = sorted(os.listdir(self.fake.mods))
        cfg = self.OT.config(bundle="maps", plan="maps", minutes=1, match_timeout=1,
                             hours=9, install="one")
        lines = []
        rep = self.OT.run(cfg, dry_run=True, log=lambda s: lines.append(s))
        self.assertEqual(sorted(os.listdir(self.fake.mods)), before, "dry run changes nothing")
        text = "\n".join(lines)
        self.assertIn("one-map install: parking the whole bundle", text)
        self.assertIn("project", text)          # project plans, not bundle plans
        self.assertNotIn("bundle-switch on --name maps, then bundle-switch selftest", text)
        for key in ALL_KEYS:
            self.assertIn(key, text, "dry run must walk %s" % key)
        # every map got a one-map plan through the patched preflight gate
        self.assertIn("script cap: 60 of 64", text)

    def test_overnight_dry_run_bundle_mode_kept_as_escape_hatch(self):
        cfg = self.OT.config(bundle="maps", plan="maps", minutes=1, match_timeout=1,
                             hours=9, install="bundle")
        lines = []
        self.OT.run(cfg, dry_run=True, log=lambda s: lines.append(s))
        text = "\n".join(lines)
        self.assertIn("install=bundle", text)
        self.assertIn("bundle-switch on --name maps, then bundle-switch selftest", text)


if __name__ == "__main__":
    args = [a for a in sys.argv if not a.startswith("--repo-tools=")]
    unittest.main(argv=args, verbosity=2)
