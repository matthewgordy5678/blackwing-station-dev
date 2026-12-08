"""Independent tests for tools/bw_probe_session.py v2 (REVIEW-PROBE-SESSION-003, Claude 4, 2026-12-07).

Only temp dirs, through BW_GAME_ROOT / BW_BACKUP_DIR / BW_PROBE_STATE; the module is reloaded per test so its
import-time constants point at the temp tree. bo7_running is mocked. The live mods.json is never read or written.
Run: py -3.12 tools/tests/test_bw_probe_session.py

Class KnownBugs holds tests for defects found in review; each is marked expectedFailure (the tool is Claude 1's file, not edited
here). When a defect is fixed its test becomes an "unexpected success": remove the decorator then.
"""
import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="bwps_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.game, self.bk, self.state = self.root / "cod25", self.root / "bk", self.root / "state" / "probe_session.json"
        self.mods_dir = self.game / "kronos" / "mods"
        self.mods_json = self.game / "kronos" / "mods.json"
        self.mods_dir.mkdir(parents=True)
        env = {"BW_GAME_ROOT": str(self.game), "BW_BACKUP_DIR": str(self.bk), "BW_PROBE_STATE": str(self.state)}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        import bw_probe_session
        self.m = importlib.reload(bw_probe_session)
        self.orig_bo7_running = self.m.bo7_running
        r = mock.patch.object(self.m, "bo7_running", return_value=False)
        self.running = r.start()
        self.addCleanup(r.stop)
        self.src_root = self.root / "src"

    # helpers
    def folder(self, name, ff=b"ff-bytes", in_mods=True):
        base = (self.mods_dir if in_mods else self.src_root) / name
        base.mkdir(parents=True, exist_ok=True)
        (base / "mod.ff").write_bytes(ff)
        (base / "mod.json").write_text("{}", encoding="utf-8")
        return base

    def write_mods(self, enabled):
        self.mods_json.write_text(json.dumps({"version": 1, "enabled": enabled}, indent=4), encoding="utf-8")

    def mods(self):
        return json.loads(self.mods_json.read_text(encoding="utf-8"))

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.m.main(list(argv))
        return rc, out.getvalue()


class Status(Base):
    def test_missing_key_is_reported_as_on(self):
        self.folder("bw_coll_probe3")
        self.write_mods({"other": True})
        rc, out = self.run_main("status")
        self.assertEqual(rc, 1)
        self.assertIn("MISSING KEY (= ON!)", out)

    def test_explicit_false_is_clean(self):
        self.folder("bw_coll_probe3")
        self.write_mods({"bw_coll_probe3": False})
        rc, out = self.run_main("status")
        self.assertEqual(rc, 0)
        self.assertNotIn("MISSING", out)

    def test_non_test_folder_without_key_is_not_flagged(self):
        self.folder("some_other_mod")
        self.write_mods({})
        self.assertEqual(self.run_main("status")[0], 0)


class ArmRestore(Base):
    def setUp(self):
        super().setUp()
        self.folder("bw_coll_probe_tp")
        self.write_mods({"bw_own_theater_kino": True, "bw_own_theater_zones2": True, "keepme": True})
        self.src = self.folder("bw_coll_probe4", in_mods=False)

    def test_round_trip(self):
        rc, _ = self.run_main("arm", "bw_coll_probe4", "--from", str(self.src), "--helper", "bw_coll_probe_tp")
        self.assertEqual(rc, 0)
        e = self.mods()["enabled"]
        self.assertTrue(e["bw_coll_probe4"] and e["bw_coll_probe_tp"])
        self.assertFalse(e["bw_own_theater_kino"] or e["bw_own_theater_zones2"])
        self.assertTrue(e["keepme"])
        self.assertTrue(self.state.exists())
        self.assertTrue((self.mods_dir / "bw_coll_probe4" / "mod.ff").exists())
        rc, _ = self.run_main("restore")
        self.assertEqual(rc, 0)
        e = self.mods()["enabled"]
        self.assertIs(e["bw_coll_probe4"], False)           # explicit false, not a missing key
        self.assertIs(e["bw_coll_probe_tp"], False)
        self.assertTrue(e["bw_own_theater_kino"] and e["bw_own_theater_zones2"])   # theater back to what it was
        self.assertFalse(self.state.exists())
        self.assertTrue(list(self.state.parent.glob("probe_session.json.done_*")))
        self.assertTrue(list(self.bk.glob("mods_json_before_arm_bw_coll_probe4_*.json")))  # backup taken

    def test_arm_forces_other_probe_off(self):
        self.folder("bw_coll_probe3")
        self.write_mods({"bw_coll_probe3": True, "bw_own_theater_kino": True})   # left ON by an earlier session
        self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))
        self.assertIs(self.mods()["enabled"]["bw_coll_probe3"], False)

    def test_missing_key_for_other_probe_gets_explicit_false(self):
        self.folder("bw_coll_probe3")       # folder present, NO key: Kronos would treat as ON
        self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))
        self.assertIs(self.mods()["enabled"]["bw_coll_probe3"], False)

    def test_double_arm_refused(self):
        self.assertEqual(self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))[0], 0)
        before = self.mods_json.read_text(encoding="utf-8")
        rc, out = self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))
        self.assertEqual(rc, 2)
        self.assertIn("already armed", out)
        self.assertEqual(self.mods_json.read_text(encoding="utf-8"), before)

    def test_different_bytes_refused_and_never_overwritten(self):
        self.folder("bw_coll_probe4", ff=b"OLD-INSTALLED")
        rc, out = self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))
        self.assertEqual(rc, 2)
        self.assertIn("different bytes", out)
        self.assertEqual((self.mods_dir / "bw_coll_probe4" / "mod.ff").read_bytes(), b"OLD-INSTALLED")
        self.assertFalse(self.state.exists())

    def test_same_bytes_already_installed_arms_without_copy(self):
        self.folder("bw_coll_probe4", ff=b"ff-bytes")
        self.assertEqual(self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))[0], 0)

    def test_keep_theater(self):
        rc, out = self.run_main("arm", "bw_own_theater_coll2b", "--from", str(self.folder("bw_own_theater_coll2b", in_mods=False)), "--keep-theater")
        self.assertEqual(rc, 0)
        e = self.mods()["enabled"]
        self.assertTrue(e["bw_own_theater_kino"] and e["bw_own_theater_zones2"])    # Kino zones stay ON
        self.assertTrue(e["bw_own_theater_coll2b"])                                  # the package itself is ON
        self.assertIn("kept", out)
        self.run_main("restore")
        e = self.mods()["enabled"]
        self.assertIs(e["bw_own_theater_coll2b"], False)
        self.assertTrue(e["bw_own_theater_kino"])

    def test_theater_off_without_keep_flag(self):
        self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))
        e = self.mods()["enabled"]
        self.assertIs(e["bw_own_theater_kino"], False)

    def test_unknown_package_without_from_refused(self):
        rc, out = self.run_main("arm", "bw_coll_probe9")
        self.assertEqual(rc, 2)
        self.assertIn("not installed", out)

    def test_missing_helper_refused_and_no_state(self):
        rc, out = self.run_main("arm", "bw_coll_probe4", "--from", str(self.src), "--helper", "bw_coll_probe_nope")
        self.assertEqual(rc, 2)
        self.assertFalse(self.state.exists())
        self.assertNotIn("bw_coll_probe4", self.mods()["enabled"])    # mods.json untouched

    def test_source_without_mod_json_refused(self):
        (self.src / "mod.json").unlink()
        self.assertEqual(self.run_main("arm", "bw_coll_probe4", "--from", str(self.src))[0], 2)


class Restore(Base):
    # PROBE-RESTORE-192b (Claude 1 decision 12-07): a restore with NOTHING armed changes nothing at all (it used to
    # force every test package OFF, which also killed the live Kino tiles package bw_own_theater_coll2d).
    def test_restore_without_state_is_a_no_op(self):
        self.folder("bw_coll_probe3")
        self.folder("bw_native_test")
        self.write_mods({"bw_coll_probe3": True, "other": True})
        before = self.mods_json.read_bytes()
        rc, out = self.run_main("restore")
        self.assertEqual(rc, 0)
        self.assertEqual(self.mods_json.read_bytes(), before)
        self.assertIn("0 key(s) changed", out)

    def test_restore_with_key_but_no_folder_is_a_no_op_without_state(self):
        self.write_mods({"bw_coll_probe_gone": True})
        self.run_main("restore")
        self.assertIs(self.mods()["enabled"]["bw_coll_probe_gone"], True)

    def test_restore_when_backup_file_is_gone_still_turns_probes_off(self):
        self.folder("bw_coll_probe4")
        self.write_mods({"bw_coll_probe4": True, "bw_own_theater_kino": False})
        self.state.parent.mkdir(parents=True)
        self.state.write_text(json.dumps({"armed": "bw_coll_probe4", "backup": str(self.root / "nope.json"),
                                          "theater_was": {"bw_own_theater_kino": True}}), encoding="utf-8")
        self.assertEqual(self.run_main("restore")[0], 0)
        e = self.mods()["enabled"]
        self.assertIs(e["bw_coll_probe4"], False)
        self.assertTrue(e["bw_own_theater_kino"])


class Isolate(Base):
    """--isolate (Claude 2, 12-07): bw_walk_der OFF while armed, its exact previous key back on restore."""
    def setUp(self):
        super().setUp()
        self.folder("bw_coll_probe3b")
        self.folder("bw_coll_probe_tp")
        self.folder("bw_walk_der")

    def arm(self, *extra):
        return self.run_main("arm", "bw_coll_probe3b", "--helper", "bw_coll_probe_tp", *extra)

    def test_without_isolate_walk_der_untouched(self):
        self.write_mods({"bw_walk_der": True})
        self.assertEqual(self.arm()[0], 0)
        self.assertIs(self.mods()["enabled"]["bw_walk_der"], True)
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8"))["isolate_was"], {})

    def test_isolate_round_trip_true(self):
        self.write_mods({"bw_walk_der": True, "keepme": True})
        rc, out = self.arm("--isolate")
        self.assertEqual(rc, 0)
        self.assertIn("ISOLATED (OFF until restore): bw_walk_der", out)
        e = self.mods()["enabled"]
        self.assertIs(e["bw_walk_der"], False)
        self.assertTrue(e["bw_coll_probe3b"] and e["bw_coll_probe_tp"] and e["keepme"])
        self.assertEqual(self.run_main("restore")[0], 0)
        e = self.mods()["enabled"]
        self.assertIs(e["bw_walk_der"], True)
        self.assertIs(e["bw_coll_probe3b"], False)

    def test_isolate_keeps_previous_false(self):
        self.write_mods({"bw_walk_der": False})
        self.arm("--isolate")
        self.run_main("restore")
        self.assertIs(self.mods()["enabled"]["bw_walk_der"], False)

    def test_isolate_missing_key_is_missing_again(self):
        self.write_mods({})                      # folder present, no key (= ON in Kronos)
        self.arm("--isolate")
        self.assertIs(self.mods()["enabled"]["bw_walk_der"], False)   # explicit OFF while armed
        self.run_main("restore")
        self.assertNotIn("bw_walk_der", self.mods()["enabled"])       # back to exactly what it was

    def test_isolate_absent_mod_is_not_added(self):
        (self.mods_dir / "bw_walk_der" / "mod.ff").unlink()
        (self.mods_dir / "bw_walk_der" / "mod.json").unlink()
        (self.mods_dir / "bw_walk_der").rmdir()
        self.write_mods({})
        rc, out = self.arm("--isolate")
        self.assertEqual(rc, 0)
        self.assertIn("none present", out)
        self.assertNotIn("bw_walk_der", self.mods()["enabled"])

    def test_restore_ignores_unknown_isolate_keys(self):
        self.write_mods({"bw_walk_der": True, "other_mod": False})
        self.arm("--isolate")
        st = json.loads(self.state.read_text(encoding="utf-8"))
        st["isolate_was"]["other_mod"] = True    # a tampered/foreign state entry
        self.state.write_text(json.dumps(st), encoding="utf-8")
        self.run_main("restore")
        self.assertIs(self.mods()["enabled"]["other_mod"], False)

    def test_status_lists_isolate_mod(self):
        self.write_mods({"bw_walk_der": True})
        self.assertIn("bw_walk_der", self.run_main("status")[1])


class Bo7Running(Base):
    def test_arm_refused_while_bo7_runs(self):
        self.running.return_value = True
        src = self.folder("bw_coll_probe4", in_mods=False)
        self.write_mods({"x": True})
        before = self.mods_json.read_text(encoding="utf-8")
        rc, out = self.run_main("arm", "bw_coll_probe4", "--from", str(src))
        self.assertEqual(rc, 2)
        self.assertIn("BO7 is running", out)
        self.assertEqual(self.mods_json.read_text(encoding="utf-8"), before)
        self.assertFalse((self.mods_dir / "bw_coll_probe4").exists())     # nothing copied
        self.assertFalse(self.state.exists())

    def test_restore_refused_while_bo7_runs(self):
        self.running.return_value = True
        self.write_mods({"bw_coll_probe4": True})
        self.assertEqual(self.run_main("restore")[0], 2)
        self.assertTrue(self.mods()["enabled"]["bw_coll_probe4"])

    def test_bo7_running_fails_closed_when_tasklist_breaks(self):
        with mock.patch.object(self.m.subprocess, "run", side_effect=OSError("no tasklist")):
            self.assertTrue(self.orig_bo7_running())

    def test_bo7_running_detects_process_name(self):
        fake = mock.Mock(stdout="Image Name   PID\ncod25-cod.exe   123\n")
        with mock.patch.object(self.m.subprocess, "run", return_value=fake):
            self.assertTrue(self.orig_bo7_running())
        fake.stdout = "INFO: No tasks are running which match the specified criteria."
        with mock.patch.object(self.m.subprocess, "run", return_value=fake):
            self.assertFalse(self.orig_bo7_running())

    def test_watch_restores_after_close(self):
        # 192b: watch restores an ARMED session (with nothing armed it changes nothing)
        self.write_mods({"bw_coll_probe4": False})
        self.folder("bw_coll_probe4")
        self.assertEqual(self.run_main("arm", "bw_coll_probe4")[0], 0)
        self.assertIs(self.mods()["enabled"]["bw_coll_probe4"], True)
        seq = iter([False, True, True, False, False])
        self.running.side_effect = lambda: next(seq)
        with mock.patch.object(self.m.time, "sleep"):
            rc, _ = self.run_main("watch", "--start-timeout", "5")
        self.assertEqual(rc, 0)
        self.assertIs(self.mods()["enabled"]["bw_coll_probe4"], False)


class KnownBugs(Base):
    """Defects found in review (reported to Claude 1). Each is expected to fail until fixed."""

    def test_corrupt_state_file_must_not_leave_probe_on(self):
        # restore() json.loads the state file unguarded: a corrupt/partial file raises and NOTHING is restored
        self.folder("bw_coll_probe4")
        self.write_mods({"bw_coll_probe4": True})
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{not json", encoding="utf-8")
        try:
            self.run_main("restore")
        except Exception:
            pass
        self.assertIs(self.mods()["enabled"]["bw_coll_probe4"], False)

    def test_restore_must_not_discard_changes_made_while_armed(self):
        # restore() replaces mods.json with the arm-time backup, so anything toggled after arm (another mod, the launcher) is lost
        self.folder("bw_coll_probe_tp")
        self.write_mods({"a": True})
        src = self.folder("bw_coll_probe4", in_mods=False)
        self.run_main("arm", "bw_coll_probe4", "--from", str(src))
        d = self.mods()
        d["enabled"]["added_while_armed"] = True
        self.mods_json.write_text(json.dumps(d), encoding="utf-8")
        self.run_main("restore")
        self.assertTrue(self.mods()["enabled"].get("added_while_armed"))

    def test_package_name_must_not_escape_mods_dir(self):
        # arm <name> joins the unvalidated name into MODS_DIR and copytree()s there
        src = self.folder("x", in_mods=False)
        outside = self.root / "outside_target"
        try:
            self.run_main("arm", "../../../outside_target", "--from", str(src))
        except Exception:
            pass
        self.assertFalse(outside.exists())

    def test_changed_mod_json_with_same_mod_ff_must_be_refused(self):
        # only mod.ff is compared; a different mod.json (descriptor/dependencies) is accepted silently
        self.folder("bw_coll_probe4", ff=b"same")
        src = self.folder("bw_coll_probe4", ff=b"same", in_mods=False)
        (src / "mod.json").write_text('{"changed": true}', encoding="utf-8")
        self.assertEqual(self.run_main("arm", "bw_coll_probe4", "--from", str(src))[0], 2)

    def test_refused_helper_must_not_leave_a_copied_package(self):
        # arm copies --from into the mods folder BEFORE validating --helper; the refusal leaves an installed package behind
        src = self.folder("bw_coll_probe4", in_mods=False)
        self.run_main("arm", "bw_coll_probe4", "--from", str(src), "--helper", "bw_coll_probe_nope")
        self.assertFalse((self.mods_dir / "bw_coll_probe4").exists())


# ZONE-NAME-GATE-301 (Claude 4): these tests arm fake mod.ff bytes; the zone gate itself is tested in
# tests/test_zone_gate_301.py, so here the check always passes.
_ZG_PATCH = None


def setUpModule():
    global _ZG_PATCH
    import bw_zone_gate
    _ZG_PATCH = mock.patch.object(bw_zone_gate, "check", lambda mod_ff, folder: {
        "ok": True, "zone": "kmod_" + str(folder), "internal": None, "failed": []})
    _ZG_PATCH.start()


def tearDownModule():
    _ZG_PATCH.stop()


if __name__ == "__main__":
    unittest.main()
