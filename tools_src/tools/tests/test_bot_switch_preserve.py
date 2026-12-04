"""Tests for bot_switch_preserve (Blackwing Station, offline only).

Run:  py -3 -I tests/test_bot_switch_preserve.py
from the bot_switch_preserve folder (or: python -m unittest discover -s tests).

Every test builds a fake Kronos dir in a temp folder (fake settings.json
+ fake players/progression.cfg).  player_bots_switch.py is imported with
stub bw_paths / bw_backup modules, exactly as the earlier audit did --
no real Kronos, no BO7, no game files.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import bot_switch_preserve as bsp  # noqa: E402


def _fake_kronos(tmp):
    kronos = os.path.join(tmp, "kronos")
    os.makedirs(os.path.join(kronos, "blackwing_botbrain_cfg"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "players"), exist_ok=True)
    return kronos


def _write_settings(kronos, values, extra_top=None):
    cfg = os.path.join(kronos, "blackwing_botbrain_cfg", "settings.json")
    doc = {"dvars": {}, "values": values, "version": 1}
    if extra_top:
        doc.update(extra_top)
    with open(cfg, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=4)
        fh.write("\n")
    return cfg


def _read_values(cfg):
    with open(cfg, encoding="utf-8") as fh:
        return json.load(fh)["values"]


def _write_progression(tmp, test_bots):
    prog = os.path.join(tmp, "players", "progression.cfg")
    with open(prog, "w", encoding="utf-8", newline="") as fh:
        fh.write("# zombies bots added to your lobby (0-3)\r\ntest_bots %d\r\n" % test_bots)
    return prog


def _load_player_bots_switch(kronos):
    """Import the REAL player_bots_switch.py against stub bw_paths/bw_backup."""
    missing = object()
    old_paths = sys.modules.get("bw_paths", missing)
    old_backup = sys.modules.get("bw_backup", missing)
    stub_paths = types.ModuleType("bw_paths")
    stub_paths.kronos = lambda: kronos
    stub_backup = types.ModuleType("bw_backup")
    stub_backup.backup = lambda paths, tag, tool=None: "stub-backup"
    sys.modules["bw_paths"] = stub_paths
    sys.modules["bw_backup"] = stub_backup
    # player_bots_switch.py is fetched read-only from the public dev repo
    # during development; the test looks for it next to this file first,
    # then in the scratch copy used to build the patch.
    try:
        for cand in (os.path.join(ROOT, "player_bots_switch.py"),
                     os.path.join(ROOT, "tests", "player_bots_switch.py")):
            if os.path.isfile(cand):
                import importlib.util
                spec = importlib.util.spec_from_file_location("player_bots_switch", cand)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
        raise unittest.SkipTest("player_bots_switch.py not shipped with the tests "
                                "(repo file needed for the realbots3 sequence test)")
    finally:
        # Keep the stubs local to the imported module. Leaving them in sys.modules
        # changes later test modules' imports (for example bw_paths.cod25).
        if old_paths is missing:
            sys.modules.pop("bw_paths", None)
        else:
            sys.modules["bw_paths"] = old_paths
        if old_backup is missing:
            sys.modules.pop("bw_backup", None)
        else:
            sys.modules["bw_backup"] = old_backup


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_botswitch_")
        self.kronos = _fake_kronos(self.tmp)
        self.cfg = os.path.join(self.kronos, "blackwing_botbrain_cfg", "settings.json")
        self.prog = _write_progression(self.tmp, 0)
        self.logs = []
        self.log = self.logs.append

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_looks_only_preserves_experiment(self):
        """(a) switch_on with only looks=True keeps kind/risky/prep/spawn/kinds."""
        _write_settings(self.kronos, {"run": "1", "debug": "1", "looks": "0", "move": "0",
                                       "spawn": "5", "kinds": "sat_spawner_zombie_base_zm",
                                       "kind": "player_tc", "player_risky": "1", "prep": "all",
                                       "looks_rig": "", "rig_body": "host", "ee_help": "0",
                                       "zcap": "0", "zfill": "0", "zomb_team": "", "allperks": "0"})
        self.assertTrue(bsp.apply_switch_on(self.cfg, log=self.log, looks=True))
        v = _read_values(self.cfg)
        self.assertEqual(v["kind"], "player_tc")
        self.assertEqual(v["player_risky"], "1")
        self.assertEqual(v["prep"], "all")
        self.assertEqual(v["spawn"], "5")
        self.assertEqual(v["kinds"], "sat_spawner_zombie_base_zm")
        self.assertEqual(v["looks"], "1")  # the explicit arg DID apply
        self.assertEqual(v["run"], "1")

    def test_b_explicit_override_wins(self):
        """(b) an explicitly passed kind/spawn beats the preserved values."""
        _write_settings(self.kronos, {"run": "1", "debug": "1", "looks": "0", "move": "0",
                                       "spawn": "5", "kinds": "", "kind": "player_tc",
                                       "player_risky": "1", "prep": "all", "looks_rig": "",
                                       "rig_body": "host", "ee_help": "0", "zcap": "0",
                                       "zfill": "0", "zomb_team": "", "allperks": "0"})
        self.assertTrue(bsp.apply_switch_on(self.cfg, log=self.log,
                                            kind="player_lobby", spawn=3, risky=False))
        v = _read_values(self.cfg)
        self.assertEqual(v["kind"], "player_lobby")
        self.assertEqual(v["spawn"], "3")
        self.assertEqual(v["player_risky"], "0")
        self.assertEqual(v["prep"], "all")  # not passed -> still preserved

    def test_c_no_file_creates_valid_defaults(self):
        """(c) switch_on with no existing file creates a valid file (old defaults)."""
        self.assertFalse(os.path.isfile(self.cfg))
        self.assertTrue(bsp.apply_switch_on(self.cfg, log=self.log, looks=True, spawn=2))
        v = _read_values(self.cfg)
        self.assertEqual(v, {"run": "1", "debug": "1", "looks": "1", "move": "0",
                             "spawn": "2", "kinds": "", "kind": "", "player_risky": "0",
                             "looks_rig": "", "rig_body": "host", "ee_help": "0",
                             "zcap": "0", "zfill": "0", "zomb_team": "", "allperks": "0"})
        raw = open(self.cfg, encoding="utf-8").read()
        self.assertTrue(raw.endswith("\n"))
        self.assertIn('"version": 1', raw)

    def test_d_corrupt_file_named_error_no_traceback(self):
        """(d) corrupt settings.json -> named BotSwitchError, file untouched, no raise."""
        with open(self.cfg, "w", encoding="utf-8") as fh:
            fh.write("{not json,,,")
        before = open(self.cfg, encoding="utf-8").read()
        with self.assertRaises(bsp.BotSwitchError) as cm:
            bsp.merge_switch_on(self.cfg, looks=True)
        self.assertIn("BotSwitchError", type(cm.exception).__name__)
        self.assertFalse(bsp.apply_switch_on(self.cfg, log=self.log, looks=True))
        self.assertTrue(any("ERROR BotSwitchError" in ln for ln in self.logs))
        self.assertFalse(any("Traceback" in ln for ln in self.logs))
        self.assertEqual(open(self.cfg, encoding="utf-8").read(), before)

    def test_e_switch_off_warns_on_test_bots(self):
        """(e) switch_off with test_bots>0 warns, naming progression.cfg + the fix."""
        _write_settings(self.kronos, {"run": "1"})
        _write_progression(self.tmp, 3)
        prog = os.path.join(self.tmp, "players", "progression.cfg")
        self.assertTrue(bsp.apply_switch_off(self.cfg, prog, log=self.log))
        self.assertFalse(os.path.isfile(self.cfg))
        warn = [ln for ln in self.logs if "WARNING" in ln]
        self.assertEqual(len(warn), 1)
        self.assertIn("progression.cfg", warn[0])
        self.assertIn("test_bots = 3", warn[0])
        self.assertIn("py -3 -I player_bots_switch.py off", warn[0])
        # ... and it did NOT change test_bots itself.
        self.assertEqual(bsp.test_bots_value(prog), 3)

    def test_e2_switch_off_quiet_when_test_bots_zero(self):
        _write_settings(self.kronos, {"run": "1"})
        _write_progression(self.tmp, 0)
        prog = os.path.join(self.tmp, "players", "progression.cfg")
        bsp.apply_switch_off(self.cfg, prog, log=self.log)
        self.assertFalse(any("WARNING" in ln for ln in self.logs))

    def test_future_and_unknown_keys_preserved(self):
        _write_settings(self.kronos, {"run": "1", "kind": "player_lobby", "prep": "names",
                                       "future_key": "keep-me"},
                        extra_top={"future_top": {"x": 1}})
        bsp.apply_switch_on(self.cfg, log=self.log, looks=True)
        with open(self.cfg, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["values"]["future_key"], "keep-me")
        self.assertEqual(doc["future_top"], {"x": 1})
        self.assertEqual(doc["values"]["kind"], "player_lobby")


class TestRealbots3Sequence(unittest.TestCase):
    """(f) The exact reported sequence, with the REAL player_bots_switch.py:
    exp realbots3, then the Maker's toggle_test call (looks/move/spawn only)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_botswitch_seq_")
        self.kronos = _fake_kronos(self.tmp)
        self.cfg = os.path.join(self.kronos, "blackwing_botbrain_cfg", "settings.json")
        self.prog = _write_progression(self.tmp, 0)
        self.logs = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_realbots3_then_test_in_bo7_keeps_experiment(self):
        # Step 0: a plain Bot Brain switch file must exist first (as in real use).
        self.assertTrue(bsp.apply_switch_on(self.cfg, log=self.logs.append))
        # Step 1: exp realbots3 (real code, stubbed bw_paths/bw_backup).
        pbs = _load_player_bots_switch(self.kronos)
        self.assertEqual(pbs.main(["exp", "realbots3"]), 0)
        v = _read_values(self.cfg)
        self.assertEqual(v["kind"], "player_lobby")
        self.assertEqual(v["spawn"], "3")
        self.assertEqual(bsp.test_bots_value(self.prog), 3)
        # Step 2: Maker toggle_test -> switch_on(looks, move, True, say, spawn=n)
        # with only the spawn number from the UI (n=3 here).
        self.assertTrue(bsp.apply_switch_on(self.cfg, log=self.logs.append,
                                            looks=False, move=False, debug=True, spawn=3))
        v = _read_values(self.cfg)
        self.assertEqual(v["kind"], "player_lobby",
                         "Maker Test-in-BO7 wiped kind back to zombie")
        self.assertEqual(v["spawn"], "3")
        self.assertEqual(v["prep"], "none")  # realbots3 sets prep none; kept, not dropped
        self.assertEqual(bsp.test_bots_value(self.prog), 3)


class TestMergedCore(unittest.TestCase):
    """merged f1: the patch was applied by hand to tools\bot_brain_core.py -- check its anchors there"""
    def test_core_has_the_merge_and_warning(self):
        text = open(os.path.join(ROOT, "bot_brain_core.py"), encoding="utf-8").read()
        for anchor in ("bot_switch_preserve.merge_switch_on",
                       "test_bots_warning(PROGRESSION",
                       "PROGRESSION = os.path.join(os.path.dirname(KRONOS)",
                       '"--looks" in argv or None',
                       "BotSwitchError"):
            self.assertIn(anchor, text, "bot_brain_core.py missing anchor: %s" % anchor)


if __name__ == "__main__":
    unittest.main(verbosity=2)
