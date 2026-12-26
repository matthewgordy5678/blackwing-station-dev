"""Job 1 (antigravity, 12-25): "Write to mod" on a PC whose Blackwing menu mod has no gsc_src.

Three cases, each in a MADE-UP Kronos folder under %TEMP% (the real cod25\\kronos is never read for writing,
never written; the test fails if any patched path is outside the temp folder):
  source   gsc_src\\zm_blackwing_ee_runner.gsc exists -> table + JSON written as before (compile part skipped here:
           acts_exe is patched to None, so no ACTS job runs; the builtin audit still runs on the fake files)
  bundle   only scripts\\zm_bwb_core.gsc with "#namespace zm_blackwing_ee_runner;" -> JSON only, no gsc_src created,
           plain SKIP line for the compile check, backup made
  missing  neither -> refused, nothing written, message names the missing Blackwing menu mod
Plus: ai_types() reads spawner names from the bundle when the mod has no gsc_src (and still skips it when it has).

Run: py -3 tests\\test_ee_write_nogsc.py   (from the staged tools folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)

import ee_core as E  # noqa: E402

MAP = "zm_test_map"
RUNNER_SRC = ("#namespace zm_blackwing_ee_runner;\n\nautoexec bwe_init()\n{\n    level thread bwe_main();\n}\n\n"
              "bwe_main()\n{\n    waitframe();\n}\n")
OTHER_MOD = "other_main()\n{\n    waitframe();\n}\n"   # a 'working mod' for the builtin audit corpus
BUNDLE = ("// bundled\n#namespace zm_blackwing_ee_data;\n\nbw_eed_fill()\n{\n}\n\n"
          "#namespace zm_blackwing_ee_runner;\n\nbwe_main()\n{\n    spawn_one(\"sat_spawner_zombie_bundleonly_zm\");\n}\n")
PATCHED = ("KRONOS", "MOD_SCRIPTS", "RUNNER", "RUNNER_BUNDLE", "DATA_GSC", "STORE_DIR", "STAGE", "EE_DIR",
           "backup_dir", "acts_exe", "_corpus", "_ai_cache")


def _ee():
    d = E.new_ee(MAP)
    d["steps"][0]["pos"] = [10.0, 20.0, 0.0]
    return d


class FakeKronos(unittest.TestCase):
    def setUp(self):
        self.real_kronos = E.KRONOS
        self.real_store = E.STORE_DIR
        self.real_store_before = self._listing(self.real_store)
        self.saved = {k: getattr(E, k) for k in PATCHED}
        self.td = tempfile.mkdtemp(prefix="bw_ee_nogsc_")
        k = os.path.join(self.td, "kronos")
        menu = os.path.join(k, "mods", "blackwing_menu")
        os.makedirs(os.path.join(menu, "scripts"))
        os.makedirs(os.path.join(k, "mods", "other_mod", "scripts"))
        with open(os.path.join(k, "mods", "other_mod", "scripts", "other.gsc"), "w", encoding="utf-8") as fh:
            fh.write(OTHER_MOD)
        E.KRONOS = k
        E.MOD_SCRIPTS = os.path.join(menu, "gsc_src")
        E.RUNNER = os.path.join(E.MOD_SCRIPTS, "zm_blackwing_ee_runner.gsc")
        E.RUNNER_BUNDLE = os.path.join(menu, "scripts", "zm_bwb_core.gsc")
        E.DATA_GSC = os.path.join(E.MOD_SCRIPTS, E.DATA_GSC_NAME)
        E.STORE_DIR = os.path.join(k, "blackwing_ee")
        E.STAGE = os.path.join(self.td, "stage")
        E.EE_DIR = os.path.join(self.td, "data_ee")
        self.bk = os.path.join(self.td, "backups", "eemaker")
        E.backup_dir = lambda: self.bk
        E.acts_exe = lambda: None           # never start an ACTS job from this test
        E._corpus = None
        E._ai_cache = None
        for name in ("KRONOS", "MOD_SCRIPTS", "RUNNER", "RUNNER_BUNDLE", "DATA_GSC", "STORE_DIR", "STAGE", "EE_DIR"):
            self.assertTrue(os.path.abspath(getattr(E, name)).startswith(os.path.abspath(self.td)), name)
        E.save(_ee())
        self.menu = menu
        self.log = []

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(E, k, v)
        shutil.rmtree(self.td, ignore_errors=True)
        self.assertEqual(self._listing(self.real_store), self.real_store_before, "real Kronos store changed")

    @staticmethod
    def _listing(d):
        if not os.path.isdir(d):
            return None
        return sorted((f, os.path.getmtime(os.path.join(d, f))) for f in os.listdir(d))

    def _write(self, rel, text):
        p = os.path.join(self.menu, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return p

    def _store(self):
        return os.path.join(E.STORE_DIR, MAP + ".json")

    # ------------------------------------------------------------------ the three cases
    def test_source_mode_unchanged(self):
        self._write(os.path.join("gsc_src", "zm_blackwing_ee_runner.gsc"), RUNNER_SRC)
        self.assertEqual(E.runner_mode(), "source")
        ok = E.write_to_mod(log=self.log.append)
        self.assertTrue(ok, self.log)
        self.assertTrue(os.path.isfile(E.DATA_GSC), "source mode must still write the generated table")
        self.assertTrue(os.path.isfile(self._store()))
        self.assertTrue(any("SKIP compile" in ln for ln in self.log), self.log)   # acts patched away, audit ran
        self.assertFalse(any(ln.startswith("SKIP  compile check: this Blackwing") for ln in self.log), self.log)

    def test_bundle_mode_json_only(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        os.makedirs(E.STORE_DIR)
        with open(self._store(), "w", encoding="utf-8") as fh:
            fh.write('{"old": 1}\n')
        self.assertEqual(E.runner_mode(), "bundle")
        ok = E.write_to_mod(log=self.log.append)
        self.assertTrue(ok, self.log)
        self.assertFalse(os.path.exists(E.MOD_SCRIPTS), "must not create gsc_src on a PC that has none")
        with open(self._store(), encoding="utf-8") as fh:
            st = json.load(fh)
        self.assertEqual(st["version"], 1)
        self.assertIn("values", st)
        self.assertTrue(any(ln.startswith("SKIP  compile check") for ln in self.log), self.log)
        self.assertFalse(any(ln.startswith("FAIL") for ln in self.log), self.log)
        self.assertFalse(any("cannot read" in ln for ln in self.log), self.log)
        backups = os.listdir(self.bk)
        self.assertEqual(len(backups), 1, backups)                     # the old store file, nothing else
        with open(os.path.join(self.bk, backups[0]), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), '{"old": 1}\n')
        with open(E.RUNNER_BUNDLE, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), BUNDLE, "the bundled game script must stay untouched")

    def test_bundle_without_runner_namespace_is_missing(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE.replace("zm_blackwing_ee_runner", "zm_other"))
        self.assertEqual(E.runner_mode(), "missing")

    def test_missing_refuses(self):
        self.assertEqual(E.runner_mode(), "missing")
        ok = E.write_to_mod(log=self.log.append)
        self.assertFalse(ok)
        self.assertTrue(any("Blackwing menu mod is missing" in ln for ln in self.log), self.log)
        self.assertFalse(os.path.exists(E.STORE_DIR))
        self.assertFalse(os.path.exists(E.MOD_SCRIPTS))
        self.assertFalse(os.path.exists(self.bk))

    def test_run_checks_missing_fails_cleanly(self):
        ok, gsc, stores, lines = E.run_checks(E.all_ee(), log=self.log.append)
        self.assertFalse(ok)
        self.assertIsNone(gsc)
        self.assertEqual(stores, {})
        self.assertTrue(any("Blackwing menu mod is missing" in ln for ln in lines), lines)

    def test_data_errors_still_block_in_bundle_mode(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        d = _ee()
        d["boss"] = E.new_boss()
        d["boss"]["health_base"] = 5                                   # error: base health must be 100 or more
        E.save(d)
        ok = E.write_to_mod(log=self.log.append)
        self.assertFalse(ok)
        self.assertFalse(os.path.exists(E.STORE_DIR))
        self.assertTrue(any("base health" in ln for ln in self.log), self.log)

    # ------------------------------------------------------------------ AI type list
    def test_ai_types_reads_bundle_without_gsc_src(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        self.assertIn("sat_spawner_zombie_bundleonly_zm", E.ai_types())

    def test_ai_types_skips_bundle_with_gsc_src(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        self._write(os.path.join("gsc_src", "zm_blackwing_ee_runner.gsc"), RUNNER_SRC)
        self.assertNotIn("sat_spawner_zombie_bundleonly_zm", E.ai_types())

    def test_builtin_audit_reads_bundle_without_gsc_src(self):
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        self.assertEqual(E.builtin_audit("my_fn()\n{\n    spawn_one(\"x\");\n}\n"), [])

    def test_from_bundles_unpacked_stays_bundle_mode(self):
        # When gsc_bundle.fill_sources() unpacks a published menu mod into gsc_src and sets from_bundles=True,
        # EE Maker must stay in bundle mode (JSON only) so it does not fail builtin_audit on a PC without Forge/Phantom.
        self._write(os.path.join("scripts", "zm_bwb_core.gsc"), BUNDLE)
        self._write(os.path.join("gsc_src", "zm_blackwing_ee_runner.gsc"), RUNNER_SRC)
        old_wb = E.WORKBENCH
        try:
            E.WORKBENCH = os.path.join(self.td, "wb")
            st = os.path.join(E.WORKBENCH, "data", "gsc_bundles", "state.json")
            os.makedirs(os.path.dirname(st), exist_ok=True)
            with open(st, "w", encoding="utf-8") as fh:
                json.dump({"from_bundles": True}, fh)
            self.assertEqual(E.runner_mode(), "bundle")
            ok = E.write_to_mod(log=self.log.append)
            self.assertTrue(ok, self.log)
            self.assertTrue(os.path.isfile(self._store()))
            self.assertFalse(os.path.isfile(E.DATA_GSC))
        finally:
            E.WORKBENCH = old_wb


if __name__ == "__main__":
    unittest.main(verbosity=2)
