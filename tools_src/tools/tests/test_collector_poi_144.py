# owner: Claude 10 (COLLECTOR-POI-144, 2026-12-07)
"""COLLECTOR-POI-144 tests: bw_probe_session watch takes, per BO7 process, only the files written between that process's own
start and close (folders 38704 / 17976 / 41972 held the NEXT boot's poi_reg.log on 12-07). Also the bo7_ff_reader platform byte.

Temp dirs only, a fake clock, mocked tasklist / process start times. No game, no live log is read or written.
Run from the tools folder: py -3.12 -m unittest tests.test_collector_poi_144
"""
import contextlib
import importlib
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "re"))
import bw_probe_session  # noqa: E402
import bo7_ff_reader as F  # noqa: E402
try:
    from tests.evidence_fixture_244 import World  # noqa: E402  (TESTER-EVIDENCE-244b)
except ImportError:  # run from tests/
    from evidence_fixture_244 import World  # noqa: E402

RE_STAMP = re.compile(r"_(\d{8}_\d{6})(?:_(\d+))?$")   # bw_runb_result.latest_session's folder pattern
A, B = 38704, 44044


class Clock:
    def __init__(self, t):
        self.t = float(t)

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += max(float(s), 0.5)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="c144_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.game = self.root / "cod25"
        (self.game / "kronos" / "mods").mkdir(parents=True)
        (self.game / "kronos" / "Logs").mkdir(parents=True)
        (self.game / "kronos" / "crash").mkdir(parents=True)
        (self.game / "kronos" / "blackwing_own_maps_out").mkdir(parents=True)
        self.out = self.root / "sessions"
        env = {"BW_GAME_ROOT": str(self.game), "BW_BACKUP_DIR": str(self.root / "bk"),
               "BW_PROBE_STATE": str(self.root / "state" / "probe_session.json"), "BW_SESSION_LOGS": str(self.out)}
        self.addCleanup(importlib.reload, bw_probe_session)  # runs last: default paths again for other tests
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.m = importlib.reload(bw_probe_session)
        self.t0 = float(int(time.time()) - 600)
        self.clock = Clock(self.t0)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))   # quiet; tests that read the output redirect again
        self.world = World(self)   # 244b: no real pid queries, a temp pid ledger and game root for the evidence

    def put(self, rel, text, t):
        p = self.game / rel
        p.write_bytes(text.encode("utf-8"))   # exact bytes (no newline translation)
        os.utime(p, (t, t))

    def poi(self, pid, t, body="hello\n"):
        self.put("poi_reg.log", "---- pid %d\n%s" % (pid, body), t)

    def smz(self, pid, t):
        self.put("kronos/Logs/stock_mod_zones.log", "11:54:44.585 Stock Mod Zones 4.10 (d3dcompiler_47.dll) in cod25-cod.exe, pid %d\n" % pid, t)

    def results(self, text, t):
        self.put("kronos/blackwing_own_maps_out/results.json", text, t)

    def crash(self, pids, t):
        body = "".join("---- 2026-12-07 13:56:%02d pid %d\nCRASH code c0000005 at cod25-cod.exe+33ad13e\n" % (i, p) for i, p in enumerate(pids))
        self.put("kronos/crash/crash.txt", body, t)

    def man(self, folder):
        return json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))

    def run_watch(self, steps, starts, *args):
        """steps: list of (action or None, pid set or None); each tasklist poll runs the next action, then returns its pids
        (the last step repeats). starts: pid -> fake start time. Returns (rc, calls)."""
        calls, i = [], [0]

        def pids():
            k = min(i[0], len(steps) - 1)
            i[0] += 1
            act, got = steps[k]
            if act and k == i[0] - 1:
                act()
            return None if got is None else set(got)

        def fake_restore():
            calls.append(("restore", sorted(os.listdir(self.out)) if self.out.exists() else []))
            return 0

        with mock.patch.object(self.m, "bo7_pids", side_effect=pids), \
                mock.patch.object(self.m, "proc_start_time", side_effect=lambda p: starts.get(p)), \
                mock.patch.object(self.m.time, "time", self.clock.time), \
                mock.patch.object(self.m.time, "sleep", self.clock.sleep), \
                mock.patch.object(self.m, "restore", side_effect=fake_restore), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            rc = self.m.main(["watch", "--poll", "1", "--grace", "0", *args])
        self.out_text = out.getvalue()
        return rc, calls

    def folders(self):
        return {d.split("_")[0]: self.out / d for d in os.listdir(self.out)}


class TheBug(Base):
    def test_overlapping_boots_each_keep_their_own_logs(self):
        """12-07 13:56: pid 38704 crashed but stayed alive while 44044 started and rewrote poi_reg.log"""
        c, t0 = self.clock, self.t0

        def a_starts():
            self.poi(A, c.t, "38704 line\n")
            self.smz(A, c.t)
            self.results('{"run": "A"}', c.t)

        def a_crashes():
            self.crash([A], c.t)

        def b_starts():
            self.poi(B, c.t, "44044 line\n")
            self.smz(B, c.t)
            self.results('{"run": "B"}', c.t)

        steps = [(None, set()), (a_starts, {A}), (a_crashes, {A}), (b_starts, {A, B}), (None, {B}), (None, set())]
        rc, calls = self.run_watch(steps, {A: t0 + 1, B: t0 + 2.5})   # B starts, then writes (t0+3)
        self.assertEqual(rc, 0)
        f = self.folders()
        self.assertEqual(sorted(f), [str(A), str(B)])
        fa, fb = f[str(A)], f[str(B)]
        self.assertEqual((fa / "poi_reg.log").read_text(encoding="utf-8"), "---- pid 38704\n38704 line\n")
        self.assertIn("pid 38704", (fa / "stock_mod_zones.log").read_text(encoding="utf-8"))
        self.assertEqual((fa / "blackwing_own_maps_results.json").read_text(encoding="utf-8"), '{"run": "A"}')
        self.assertTrue((fa / "crash.txt").is_file())
        ma = self.man(fa)
        self.assertEqual(ma["pid"], A)
        self.assertIn("44044", ma["files"]["poi_reg.log"]["later_not_taken"])
        self.assertIn("next boot", ma["files"]["blackwing_own_maps_results.json"]["later_not_taken"])
        self.assertIs(ma["files"]["poi_reg.log"]["pid_matches"], True)
        self.assertIsNotNone(ma["next_boot"])
        self.assertEqual((fb / "poi_reg.log").read_text(encoding="utf-8"), "---- pid 44044\n44044 line\n")
        self.assertEqual((fb / "blackwing_own_maps_results.json").read_text(encoding="utf-8"), '{"run": "B"}')
        mb = self.man(fb)
        self.assertFalse(mb["files"]["crash.txt"]["copied"])
        self.assertIn("no crash.txt section for pid 44044", mb["files"]["crash.txt"]["reason"])
        # both folders are final (not .live) before restore runs, and match the Run B reader's pattern
        self.assertEqual(calls[-1][0], "restore")
        self.assertEqual(sorted(calls[-1][1]), sorted(os.listdir(self.out)))
        for d in calls[-1][1]:
            self.assertRegex(d, RE_STAMP)
            self.assertNotIn(".live", d)

    def test_next_boot_rewrites_before_any_snapshot(self):
        """the old process's log is already gone: nothing is taken, and the manifest says why (no wrong file)"""
        c, t0 = self.clock, self.t0
        self.poi(B, t0 - 100)   # what the disk holds when watch first looks: already the next boot's log
        steps = [(None, {A}), (lambda: self.poi(B, c.t), {B}), (None, set())]
        self.run_watch(steps, {A: t0 - 300, B: t0 + 1})
        ma = self.man(self.folders()[str(A)])
        self.assertFalse(ma["files"]["poi_reg.log"]["copied"])
        self.assertIn("names pid 44044", ma["files"]["poi_reg.log"]["reason"])
        self.assertFalse((self.folders()[str(A)] / "poi_reg.log").exists())

    def test_restart_within_grace_is_its_own_session(self):
        c, t0 = self.clock, self.t0
        steps = [(lambda: self.poi(A, c.t), {A}), (None, set()), (lambda: self.poi(B, c.t), {B}), (None, set())]
        rc, calls = self.run_watch(steps, {A: t0, B: t0 + 2}, )
        # --grace 0 in run_watch: the restart came on the very next poll, so it is still caught only when grace allows;
        # with grace 0 the watch ends after A
        self.assertEqual(sorted(self.folders()), [str(A)])
        self.clock = Clock(self.t0 + 1000)
        shutil.move(str(self.out), str(self.root / "sessions_first"))  # keep, not delete
        steps = [(lambda: self.poi(A, self.clock.t), {A}), (None, set()), (lambda: self.poi(B, self.clock.t), {B}), (None, set())]
        calls = []
        i = [0]

        def pids():
            k = min(i[0], len(steps) - 1)
            i[0] += 1
            act, got = steps[k]
            if act and k == i[0] - 1:
                act()
            return set(got)

        with mock.patch.object(self.m, "bo7_pids", side_effect=pids), \
                mock.patch.object(self.m, "proc_start_time", side_effect=lambda p: {A: self.t0 + 1000, B: self.t0 + 1002}[p]), \
                mock.patch.object(self.m.time, "time", self.clock.time), \
                mock.patch.object(self.m.time, "sleep", self.clock.sleep), \
                mock.patch.object(self.m, "restore", side_effect=lambda: calls.append(sorted(os.listdir(self.out))) or 0), \
                contextlib.redirect_stdout(io.StringIO()):
            self.m.main(["watch", "--poll", "1", "--grace", "30"])
        self.assertEqual(len(calls), 1)                       # one restore, after both
        self.assertEqual(sorted(d.split("_")[0] for d in calls[0]), [str(A), str(B)])


class Window(Base):
    def session(self, pid=A, start=None):
        return self.m.Session(pid, self.t0 if start is None else start, str(self.out))

    def test_file_from_before_start_not_taken(self):
        self.results('{"old": 1}', self.t0 - 3600)            # the 13:31 kino_walk file every 12-07 folder carried
        self.poi(A, self.t0 + 5)
        s = self.session()
        s.snapshot(self.t0 + 10)
        folder = s.close(self.t0 + 20)
        man = self.man(folder)
        self.assertFalse(man["files"]["blackwing_own_maps_results.json"]["copied"])
        self.assertIn("before this BO7 start", man["files"]["blackwing_own_maps_results.json"]["reason"])
        self.assertTrue(man["files"]["poi_reg.log"]["copied"])

    def test_file_written_after_close_not_taken(self):
        self.poi(A, self.t0 + 5)
        s = self.session()
        s.snapshot(self.t0 + 6)
        self.results('{"late": 1}', self.t0 + 50)
        folder = s.close(self.t0 + 20)
        r = self.man(folder)["files"]["blackwing_own_maps_results.json"]
        self.assertFalse(r["copied"])
        self.assertIn("after this session (closed)", r["reason"])

    def test_other_pid_log_never_taken_even_inside_window(self):
        self.smz(B, self.t0 + 5)
        s = self.session()
        folder = s.close(self.t0 + 20)
        r = self.man(folder)["files"]["stock_mod_zones.log"]
        self.assertFalse(r["copied"])
        self.assertIn("names pid 44044", r["reason"])

    def test_log_without_pid_line_uses_window(self):
        self.put("poi_reg.log", "no header yet\n", self.t0 + 5)
        folder = self.session().close(self.t0 + 20)
        r = self.man(folder)["files"]["poi_reg.log"]
        self.assertTrue(r["copied"])
        self.assertIsNone(r["log_pid"])
        self.assertIsNone(r["pid_matches"])

    def test_crash_section_rule(self):
        self.crash([17976, A, B], self.t0 + 5)                 # append-only: other pids' sections around ours are fine
        folder = self.session().close(self.t0 + 20)
        r = self.man(folder)["files"]["crash.txt"]
        self.assertTrue(r["copied"])
        self.assertTrue(r["pid_section"])
        self.crash([17976], self.t0 + 25)
        folder2 = self.session(start=self.t0 + 21).close(self.t0 + 30)
        self.assertFalse(self.man(folder2)["files"]["crash.txt"]["copied"])

    def test_last_good_snapshot_kept_and_not_recopied(self):
        self.poi(A, self.t0 + 5, "first\n")
        s = self.session()
        s.snapshot(self.t0 + 6)
        s.snapshot(self.t0 + 7)                                # unchanged: no second copy
        self.poi(A, self.t0 + 8, "first\nsecond\n")
        s.snapshot(self.t0 + 9)
        self.poi(B, self.t0 + 10)                              # the next boot rewrites it
        folder = s.close(self.t0 + 11)
        self.assertEqual((Path(folder) / "poi_reg.log").read_text(encoding="utf-8"), "---- pid 38704\nfirst\nsecond\n")
        r = self.man(folder)["files"]["poi_reg.log"]
        self.assertEqual(r["snapshots"], 2)
        self.assertIn("names pid 44044", r["later_not_taken"])
        self.assertEqual(len(r["sha256"]), 64)
        self.assertEqual(r["bytes"], len("---- pid 38704\nfirst\nsecond\n".encode()))

    def test_copy_keeps_source_time_and_manifest_fields(self):
        self.results('{"values": {}}', self.t0 + 5)
        folder = self.session().close(self.t0 + 20)
        self.assertEqual(int(os.path.getmtime(Path(folder) / "blackwing_own_maps_results.json")), int(self.t0 + 5))
        man = self.man(folder)
        for k in ("pid", "saved", "start", "close", "rule", "files", "next_boot"):
            self.assertIn(k, man)
        self.assertEqual(man["saved"], man["close"])
        self.assertEqual(set(man["files"]), {n for n, _p, _k in self.m.SESSION_FILES})

    def test_live_folder_until_close(self):
        self.poi(A, self.t0 + 5)
        s = self.session()
        s.snapshot(self.t0 + 6)
        self.assertTrue(s.folder.endswith(".live"))
        self.assertIsNone(RE_STAMP.search(os.path.basename(s.folder)))   # the Run B reader never picks a running session
        folder = s.close(self.t0 + 20)
        self.assertRegex(os.path.basename(folder), RE_STAMP)
        self.assertEqual(os.listdir(self.out), [os.path.basename(folder)])
        self.assertFalse([n for n in os.listdir(folder) if n.endswith(".part")])

    def test_nothing_ours_still_leaves_a_manifest(self):
        self.poi(B, self.t0 + 5)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            folder = self.session().close(self.t0 + 20)
        self.assertEqual(sorted(os.listdir(folder)), ["evidence.json", "manifest.json"])
        self.assertIn("NOT taken: poi_reg.log (names pid 44044", out.getvalue())
        # TESTER-EVIDENCE-244: nothing of this pid was taken -> the folder is no gameplay evidence
        ev = json.loads(Path(folder, "evidence.json").read_text(encoding="utf-8"))
        self.assertTrue(ev["verdict"].startswith("UNVERIFIED: pid %d is not running and no independent record" % A),
                        ev["verdict"])   # 244b: the closed pid is not proven either
        self.assertIn("no log that names pid %d from its own run; "
                      "no screenshot, result or pid log written during this run" % A, ev["verdict"])
        self.assertIn("session evidence: UNVERIFIED", out.getvalue())

    def test_snapshot_never_raises(self):
        self.poi(A, self.t0 + 5)
        s = self.session()
        with mock.patch.object(self.m.os, "makedirs", side_effect=OSError("disk full")):
            s.snapshot(self.t0 + 6)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertIsNone(s.close(self.t0 + 7))
        self.assertIn("WARNING: session logs not saved", out.getvalue())


class Helpers(Base):
    def test_bo7_pids_parses_every_process(self):
        csv = '"cod25-cod.exe","38704","Console","1","9,000 K"\n"cod25-cod.exe","44044","Console","1","8,000 K"\n'
        with mock.patch.object(self.m.subprocess, "run", return_value=mock.Mock(stdout=csv)):
            self.assertEqual(self.m.bo7_pids(), {A, B})
        with mock.patch.object(self.m.subprocess, "run", return_value=mock.Mock(stdout="INFO: No tasks are running\n")):
            self.assertEqual(self.m.bo7_pids(), set())
        with mock.patch.object(self.m.subprocess, "run", side_effect=OSError):
            self.assertIsNone(self.m.bo7_pids())

    def test_proc_start_time_of_this_process(self):
        t = self.m.proc_start_time(os.getpid())
        if os.name != "nt":
            self.assertIsNone(t)
            return
        self.assertIsNotNone(t)
        self.assertLessEqual(t, time.time() + 1)
        self.assertGreater(t, time.time() - 24 * 3600)
        self.assertIsNone(self.m.proc_start_time(None))

    def test_pid_of_bytes_matches_log_pid(self):
        self.assertEqual(self.m.pid_of_bytes(b"---- pid 38704\r\nx\n", "poi"), A)
        self.assertEqual(self.m.pid_of_bytes(b"13:56:44.731 Stock Mod Zones 4.10 (d3dcompiler_47.dll) in cod25-cod.exe, pid 44044\r\n", "smz"), B)
        self.assertIsNone(self.m.pid_of_bytes(b"", "poi"))

    def test_tasklist_unknown_keeps_waiting(self):
        c, t0 = self.clock, self.t0
        steps = [(None, None), (lambda: self.poi(77, c.t), {77}), (None, set())]
        self.run_watch(steps, {77: t0 + 1})
        self.assertEqual(sorted(self.folders()), ["77"])

    def test_no_logs_restores_only(self):
        c, t0 = self.clock, self.t0
        _rc, calls = self.run_watch([(lambda: self.poi(A, c.t), {A}), (None, set())], {A: t0}, "--no-logs")
        self.assertEqual(calls, [("restore", [])])

    def test_never_started(self):
        _rc, calls = self.run_watch([(None, set())], {}, "--start-timeout", "3")
        self.assertEqual(calls, [("restore", [])])
        self.assertIn("BO7 never started", self.out_text)

    def test_crash_txt_is_kind_crash_and_legacy_save_unchanged(self):
        rows = {n: k for n, _p, k in self.m.SESSION_FILES}
        self.assertEqual(rows["crash.txt"], "crash")
        self.crash([A], self.t0)
        self.poi(A, self.t0)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            folder = self.m.save_session_logs(A, when="20261207_120000")
        man = self.man(folder)
        self.assertTrue(man["files"]["crash.txt"]["copied"])
        self.assertNotIn("log_pid", man["files"]["crash.txt"])   # not read as a pid-line log
        self.assertNotIn("WARNING", out.getvalue())


class FFReaderPlatform(unittest.TestCase):
    def test_platform_is_byte_4(self):
        h = b"IWffa100" + struct.pack("<IIII", 0x19, 0, 0, 0)
        h += b"\0" * (0xE0 - len(h))
        self.assertEqual(F.parse_header(h)["platform"], "a")
        self.assertEqual(F.parse_header(b"IWffz100" + h[8:])["platform"], "z")
        with self.assertRaises(ValueError):
            F.parse_header(b"KRN7" + h[4:])


if __name__ == "__main__":
    unittest.main()
