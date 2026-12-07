# owner: Claude 4 (PROBE-RESTORE-192, 2026-12-07; bug found by Claude 8)
"""restore() must put back the exact pre-arm state of every key arm changed. Today's case: Kino's real tiles package
bw_own_theater_coll2d (true) matches the test prefix bw_own_theater_coll, so arm (Harvest) switched it off and restore
left it off. Scratch mirror only (BW_GAME_ROOT / BW_BACKUP_DIR / BW_PROBE_STATE / BW_SESSION_LOGS, module reloaded);
bo7_running is mocked. The live mods.json is never read or written.
Run from tools: py -3.12 -m unittest tests.test_probe_restore_192"""
import json
import os
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_bw_probe_session import Base  # noqa: E402

KINO = {"bw_own_theater_00": True, "bw_own_theater_guns": True}


class Mirror(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"BW_SESSION_LOGS": str(self.root / "logs")})
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(str(self.m.MODS_JSON).startswith(str(self.root)))      # never the real game folder
        for n in ("bw_own_theater_coll2d", "bw_own_harvest_coll", "bw_coll_probe4", "bw_walk_der"):
            self.folder(n)

    def before(self):
        e = dict(KINO, bw_own_theater_coll2d=True, bw_own_harvest_coll=False, bw_coll_probe4=False,
                 bw_walk_der=True, other_mod=True)
        self.write_mods(e)
        return e


class TodaysCase(Mirror):
    def test_coll2d_true_arm_harvest_restore_true(self):
        want = self.before()
        rc, out = self.run_main("arm", "bw_own_harvest_coll")
        self.assertEqual(rc, 0, out)
        armed = self.mods()["enabled"]
        self.assertIs(armed["bw_own_theater_coll2d"], False)          # arm still isolates the Kino tiles
        self.assertIs(armed["bw_own_harvest_coll"], True)
        self.assertIs(json.loads(self.state.read_text())["pre_arm"]["bw_own_theater_coll2d"], True)
        rc, out = self.run_main("restore")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.mods()["enabled"], want)                # EXACT pre-arm state, every key
        self.assertIn("bw_own_theater_coll2d", out)                   # before/after diff printed
        self.assertIn("False -> True", out)

    def test_restore_twice_is_a_no_op(self):
        want = self.before()
        self.run_main("arm", "bw_own_harvest_coll")
        self.run_main("restore")
        time.sleep(0.02)
        rc, out = self.run_main("restore")
        self.assertEqual(rc, 0)
        self.assertEqual(self.mods()["enabled"], want)
        self.assertIn("0 key(s) changed", out)


class Exact(Mirror):
    def test_isolate_and_theater_back_and_newly_installed_probe_off(self):
        want = self.before()
        rc, out = self.run_main("arm", "bw_coll_probe5", "--from", str(self.folder("bw_coll_probe5", in_mods=False)), "--isolate")
        self.assertEqual(rc, 0, out)
        e = self.mods()["enabled"]
        self.assertIs(e["bw_walk_der"], False)
        self.assertIs(e["bw_own_theater_00"], False)
        self.run_main("restore")
        got = self.mods()["enabled"]
        self.assertIs(got.pop("bw_coll_probe5"), False)     # was missing before arm, folder now installed: explicit OFF
        self.assertEqual(got, want)

    def test_missing_non_test_key_is_missing_again(self):
        e = self.before()
        del e["bw_walk_der"]
        self.write_mods(e)
        self.run_main("arm", "bw_coll_probe4", "--isolate")
        self.assertIs(self.mods()["enabled"]["bw_walk_der"], False)
        self.run_main("restore")
        self.assertNotIn("bw_walk_der", self.mods()["enabled"])

    def test_change_made_while_armed_to_an_untouched_key_survives(self):
        self.before()
        self.run_main("arm", "bw_coll_probe4")
        m = self.mods()
        m["enabled"]["other_mod"] = False
        self.mods_json.write_text(json.dumps(m), encoding="utf-8")
        self.run_main("restore")
        self.assertIs(self.mods()["enabled"]["other_mod"], False)

    def test_refused_while_bo7_runs_and_nothing_changes(self):
        self.before()
        self.run_main("arm", "bw_coll_probe4")
        armed = self.mods()
        self.running.return_value = True
        rc, out = self.run_main("restore")
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED", out)
        self.assertEqual(self.mods(), armed)
        self.assertTrue(self.state.exists())


class OldState(Mirror):
    def test_old_format_state_uses_its_arm_backup(self):
        """a session armed by the pre-192 tool (no pre_arm): values come from its arm-time mods.json backup"""
        want = self.before()
        bk = self.root / "bk_before_arm.json"
        bk.write_text(json.dumps({"enabled": want}), encoding="utf-8")
        e = dict(want, bw_own_theater_coll2d=False, bw_own_theater_00=False, bw_own_theater_guns=False, bw_coll_probe4=True)
        self.write_mods(e)
        self.state.parent.mkdir(parents=True)
        self.state.write_text(json.dumps({"armed": "bw_coll_probe4", "backup": str(bk), "theater_was": KINO,
                                          "isolate_was": {}}), encoding="utf-8")
        self.run_main("restore")
        self.assertEqual(self.mods()["enabled"], want)


class Fix192b(Mirror):
    """Claude 8 verify of 192 (PARTIAL): a 2nd restore / watch with nothing armed after a THEATER session set coll2d
    true -> false. And arm must not leave mods.json armed with no state when it fails half way."""

    def test_second_restore_after_theater_session_is_a_no_op(self):
        want = self.before()                                   # coll2d true
        rc, out = self.run_main("arm", "bw_own_theater_coll2d", "--keep-theater")
        self.assertEqual(rc, 0, out)
        self.assertIs(self.mods()["enabled"]["bw_own_theater_coll2d"], True)
        self.run_main("restore")
        self.assertEqual(self.mods()["enabled"], want)
        b = self.mods_json.read_bytes()
        rc, out = self.run_main("restore")                     # nothing armed now
        self.assertEqual(rc, 0)
        self.assertEqual(self.mods_json.read_bytes(), b)
        self.assertIn("0 key(s) changed", out)
        self.assertIs(self.mods()["enabled"]["bw_own_theater_coll2d"], True)

    def test_watch_with_nothing_armed_changes_nothing(self):
        self.before()
        b = self.mods_json.read_bytes()
        seq = iter([False, True, False, False])
        self.running.side_effect = lambda: next(seq, False)
        with mock.patch.object(self.m.time, "sleep"):
            rc, _ = self.run_main("watch", "--start-timeout", "5", "--no-logs", "--grace", "0", "--poll", "0")
        self.assertEqual(rc, 0)
        self.assertEqual(self.mods_json.read_bytes(), b)

    def test_exception_in_save_leaves_mods_unarmed_and_restore_is_harmless(self):
        want = self.before()
        b = self.mods_json.read_bytes()
        with mock.patch.object(self.m, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.run_main("arm", "bw_own_harvest_coll")
        self.assertEqual(self.mods_json.read_bytes(), b)        # mods.json never armed
        self.assertTrue(self.state.exists())                   # state written first, atomically
        self.assertFalse(os.path.exists(str(self.state) + ".tmp"))
        self.run_main("restore")
        self.assertEqual(self.mods()["enabled"], want)

    def test_exception_in_sha8_writes_nothing(self):
        self.before()
        b = self.mods_json.read_bytes()
        with mock.patch.object(self.m, "sha8", side_effect=OSError("mod.ff unreadable")):
            with self.assertRaises(OSError):
                self.run_main("arm", "bw_own_harvest_coll")
        self.assertEqual(self.mods_json.read_bytes(), b)
        self.assertFalse(self.state.exists())

    def test_unreadable_state_turns_off_pure_probes_only(self):
        e = self.before()
        e["bw_coll_probe4"] = True
        self.write_mods(e)
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{half", encoding="utf-8")
        rc, out = self.run_main("restore")
        got = self.mods()["enabled"]
        self.assertIs(got["bw_coll_probe4"], False)
        self.assertIs(got["bw_own_theater_coll2d"], True)       # a live map package is never forced off
        self.assertIn("check the bw_own_*_coll keys by hand", out)


if __name__ == "__main__":
    import unittest
    unittest.main()
