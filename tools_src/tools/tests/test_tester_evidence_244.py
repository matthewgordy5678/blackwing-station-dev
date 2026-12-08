# owner: Claude 10 (TESTER-EVIDENCE-244 / 244b / 244c / 244d, 2026-12-07)
"""TESTER-EVIDENCE-244 (owner rule 12-07): a tester PASS needs evidence from a real BO7 session; no evidence or stale /
mismatched evidence = UNVERIFIED, dry / static = STATIC-OK, which never counts as complete. Every test below tries a fake
PASS (old logs, a missing pid, a dry run, a reused pid, a hand-written or edited evidence.json, a copied old result) and
must not get one; one honest run must still PASS. 244b (Claude 8's FAIL): a pid that is not cod25-cod.exe (explorer.exe's
REAL pid), an invented dead pid whose start only the json gives, and a "screenshot" that is no image must fail too.
244c (Claude 8's third forgery): an invented pid with a fake SMZ start line, a poi log and a noise PNG all inside the
folder must fail: proof only from the pid ledger or the live install-path logs, screenshots only with a ledger hash.
No game, no input: game_pids, save_screenshot, the input gates, the Windows pid queries, the pid ledger and the game root
are replaced (tests/evidence_fixture_244.World), temp dirs only. RealWindows asks real Windows read-only (tasklist,
OpenProcess with query-limited rights) about explorer.exe and an unused pid.
Run from tools: py -3.12 -m unittest tests.test_tester_evidence_244"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_tester_core as C  # noqa: E402
import bw_live_evidence as EV  # noqa: E402
try:
    from tests.evidence_fixture_244 import PNG, World, png_bytes  # noqa: E402
except ImportError:  # run from tests/
    from evidence_fixture_244 import PNG, World, png_bytes  # noqa: E402

PID = 9092
SMZ = "12:53:30.959 Stock Mod Zones 4.10 (d3dcompiler_47.dll) in cod25-cod.exe, pid %d\n"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


LIVE = [{"type": "screenshot", "name": "spawn"}, {"type": "wait", "s": 0.01}]


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="ev244_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.pid_t0 = time.time() - 60          # the BO7 pid's start as Windows reports it
        self.log = self.t / "poi_reg.log"
        self.smz = self.t / "smz.log"
        self.write_logs(PID)
        (self.t / "hand").mkdir()
        self.shots = []

        def shot(path, *a, **k):
            self.shots.append(path)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(PNG + b"shot%d" % len(self.shots))   # a real 1280x720 PNG, a new sha each
            return path, path
        for name, val in (("game_pids", lambda: [PID]), ("save_screenshot", shot), ("GONE_RECHECK_S", 0.0),
                          ("HAND_DIR", str(self.t / "hand")), ("LOG_FILE", str(self.log)), ("SMZ_LOG", str(self.smz)),
                          ("owner_session_reason", lambda *a, **k: None), ("live_auth_reason", lambda *a, **k: None),
                          ("game_windows", lambda: []), ("run_log_doctor", lambda f: None)):
            p = mock.patch.object(C, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.world = World(self, starts={PID: self.pid_t0})   # only BO7 pid 9092 runs (cod25-cod.exe)
        self.starts = self.world.starts

    def write_logs(self, pid, mtime=None):
        self.log.write_text("---- pid %d\nlobby: menu\n" % pid, encoding="utf-8")
        self.smz.write_text(SMZ % pid, encoding="utf-8")
        if mtime is not None:
            for p in (self.log, self.smz):
                os.utime(p, (mtime, mtime))

    def runner(self, steps, pid=PID, report=False, collect=None):
        sc = {"name": "ev244", "steps": steps}
        if collect is not None:
            sc["collect"] = collect
        r = C.Runner(sc, folder=str(self.t / "run"), report=report, launch_authorized=True)
        if pid:
            r._note_game(pid)
        r.safety.wait_input_ok = lambda *a, **k: None
        r.safety.check_security = lambda *a, **k: None
        r.safety.watch_esc = lambda *a, **k: False
        return r

    @property
    def run_dir(self):
        return str(self.t / "run")


class HonestRun(Base):
    def test_real_session_evidence_passes(self):
        r = self.runner(LIVE)
        self.assertEqual(r.run(), "PASS")
        ev = json.loads((self.t / "run" / EV.EVIDENCE_FILE).read_text(encoding="utf-8"))
        self.assertEqual((ev["pid"], ev["pid_start"], ev["verdict"]), (PID, self.pid_t0, EV.OK))
        self.assertEqual((ev["pid_proof"], ev["image"]), ("live (%s)" % self.world.bo7, self.world.bo7))
        self.assertTrue([f for f in ev["files"] if f["kind"] == "shot" and f["image"] == "png 1280x720"
                         and f["in_ledger"]])
        rows = [json.loads(x) for x in self.world.ledger_rows()]   # running BO7, the screenshot, the 2 copied logs (244d)
        self.assertEqual([("image" in x, "shot_sha256" in x, x.get("name") if "sha256" in x else None) for x in rows],
                         [(True, False, None), (False, True, None), (False, False, "poi_reg.log"),
                          (False, False, "stock_mod_zones.log")])
        self.assertTrue(all(f["in_ledger"] for f in ev["files"]))
        self.assertEqual({f["kind"] for f in ev["files"]}, {"poi", "smz", "shot"})
        self.assertTrue(all(len(f["sha256"]) == 64 for f in ev["files"]))
        self.assertEqual(EV.check(self.run_dir), (True, []))
        self.assertEqual(EV.main(["check", self.run_dir]), 0)
        steps = json.loads((self.t / "run" / "steps.json").read_text(encoding="utf-8"))
        self.assertEqual((steps["result"], steps["evidence"]), ("PASS", EV.OK))


class FakePassRuns(Base):
    """each one would have been PASS before 244"""

    def test_dry_run_is_static_ok(self):
        r = self.runner(LIVE)
        r.dry, r.folder = True, self.run_dir          # gate only: a dry run() still inspects the real launcher
        os.makedirs(r.folder, exist_ok=True)
        res = r._evidence_gate("PASS", time.time(), [])
        self.assertTrue(res.startswith("STATIC-OK (dry run"), res)
        self.assertNotIn("PASS", res)
        self.assertFalse(os.path.exists(os.path.join(r.folder, EV.EVIDENCE_FILE)))

    def test_script_without_a_game_step_is_static_ok(self):
        res = self.runner([{"type": "wait", "s": 0.01}], pid=None).run()
        self.assertTrue(res.startswith("STATIC-OK (no game step"), res)

    def test_missing_pid(self):
        res = self.runner(LIVE, pid=None).run()
        self.assertEqual(res, "UNVERIFIED: no BO7 pid for this run")
        self.assertEqual(len(self.shots), 1)          # the screenshot was taken, it just proves nothing alone

    def test_pid_windows_does_not_know(self):
        self.starts.clear()
        res = self.runner(LIVE).run()
        self.assertTrue(res.startswith("UNVERIFIED: no start time for BO7 pid 9092"), res)

    def test_old_logs_from_before_this_pid(self):
        self.write_logs(PID, mtime=self.pid_t0 - 3600)    # yesterday's logs, same pid number
        res = self.runner(LIVE).run()
        self.assertTrue(res.startswith("UNVERIFIED:"), res)
        self.assertIn("poi_reg.log is stale", res)
        self.assertIn("stock_mod_zones.log is stale", res)
        self.assertIn("no log that names pid 9092", res)

    def test_logs_of_another_bo7_start(self):
        self.write_logs(3956)
        res = self.runner(LIVE).run()
        self.assertTrue(res.startswith("UNVERIFIED:"), res)
        self.assertIn("poi_reg.log names pid 3956, not 9092", res)

    def test_old_collected_result_without_new_files(self):
        """only logs from before the run plus a probe result from an old session: nothing was written during this run"""
        self.write_logs(PID, mtime=time.time() - 30)      # in the pid's life, but before this run started
        src = self.t / "cod25" / "kronos" / "probe_out"
        src.mkdir(parents=True)
        (src / "results.json").write_text('{"values": {}}', encoding="utf-8")
        os.utime(src / "results.json", (self.pid_t0 - 86400,) * 2)
        with mock.patch.object(C, "COD25", str(self.t / "cod25")):
            res = self.runner([{"type": "wait", "s": 0.01}], collect=[
                {"from": "kronos/probe_out/results.json", "as": "probe_results.json"}], report=True).run()
        self.assertTrue(res.startswith("UNVERIFIED:"), res)
        self.assertIn("probe_results.json is stale", res)
        self.assertIn("no screenshot, result or pid log written during this run", res)

    def test_evidence_module_missing(self):
        with mock.patch.object(C, "EV", None):
            res = self.runner(LIVE).run()
        self.assertTrue(res.startswith("UNVERIFIED: tools/bw_live_evidence.py missing"), res)

    def test_other_results_and_sub_runs_unchanged(self):
        r = self.runner(LIVE)
        r.folder = self.run_dir
        os.makedirs(r.folder, exist_ok=True)
        for res in ("FAIL: x", "INCOMPLETE: y", "STOPPED"):
            self.assertEqual(r._evidence_gate(res, time.time(), []), res)
        sub = C.Runner({"name": "sub", "steps": LIVE}, safety=r.safety, folder=self.run_dir, report=False)
        self.assertEqual(sub._evidence_gate("PASS", time.time(), []), "PASS")   # the parent run is gated


class CallerSafety(Base):
    """Test Everything runs the Auto Tester with its own Safety: it asks for the gate with gate_evidence=True"""

    def test_gate_evidence_flag_with_a_shared_safety(self):
        shared = self.runner(LIVE).safety
        r = C.Runner({"name": "te", "steps": LIVE}, safety=shared, folder=self.run_dir, report=False, gate_evidence=True)
        r.folder = self.run_dir
        os.makedirs(r.folder, exist_ok=True)
        self.assertEqual(r._evidence_gate("PASS", time.time(), []), "UNVERIFIED: no BO7 pid for this run")
        sub = C.Runner({"name": "sub", "steps": LIVE}, safety=shared, folder=self.run_dir, report=False)
        self.assertEqual(sub._evidence_gate("PASS", time.time(), []), "PASS")      # pack_test sub-run: parent is gated

    def test_test_everything_never_green_without_evidence(self):
        import test_everything_core as T
        seen = {}

        class FakeRunner:
            def __init__(self, script, overrides=None, **kw):
                seen.update(kw)
                self.shots, self.records = [], []

            def run(self):
                return seen["result"]
        ctx = T.Ctx(log=lambda s: None, cfg=T.load_config(), out=str(self.t / "te"))
        got = {}
        for res in ("PASS", "UNVERIFIED: no BO7 pid for this run", "STATIC-OK (no game step in this script; never counts "
                                                                    "as complete)"):
            seen.clear()
            seen["result"] = res
            with mock.patch.object(C, "Runner", FakeRunner), mock.patch.object(C, "load_script", lambda n: {"steps": LIVE}), \
                    mock.patch.object(T, "wait_gate", lambda *a, **k: True), \
                    mock.patch.object(T, "assert_game_closed", lambda *a: None), \
                    mock.patch.object(T, "testmode", lambda on: (True, "ok")), \
                    mock.patch.object(T, "close_game", lambda log: None), mock.patch.object(ctx, "get_safety", lambda: None):
                it = T.run_script_item(ctx, "ingame", "x", "x")
            self.assertIs(seen["gate_evidence"], True)
            got[res[:10]] = it["status"]
        self.assertEqual(got, {"PASS": T.GREEN, "UNVERIFIED": T.YELLOW, "STATIC-OK ": T.YELLOW})


class TamperedEvidence(Base):
    def good_folder(self):
        r = self.runner(LIVE)
        self.assertEqual(r.run(), "PASS")
        return self.run_dir

    def test_no_evidence_file(self):
        os.makedirs(self.run_dir)
        ok, why = EV.check(self.run_dir)
        self.assertFalse(ok)
        self.assertIn("no readable evidence.json", why[0])
        self.assertEqual(EV.main(["check", self.run_dir]), 1)

    def test_file_changed_after_the_run(self):
        d = self.good_folder()
        shot = next(f["name"] for f in load(os.path.join(d, EV.EVIDENCE_FILE))["files"] if f["kind"] == "shot")
        Path(d, shot).write_bytes(b"another picture")
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertIn("%s changed after the run (sha256 differs)" % shot, why)

    def test_file_removed(self):
        d = self.good_folder()
        os.replace(os.path.join(d, "poi_reg.log"), str(self.t / "moved.log"))
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertIn("poi_reg.log is missing", why)

    def test_hand_written_evidence_for_files_that_do_not_exist(self):
        os.makedirs(self.run_dir)
        now = time.time()
        ev = {"pid": PID, "pid_start": now - 100, "run_start": now - 50, "t_end": now,
              "files": [{"name": "poi_reg.log", "kind": "poi", "sha256": "0" * 64, "mtime": now - 10, "log_pid": PID},
                        {"name": "shot.png", "kind": "shot", "sha256": "0" * 64, "mtime": now - 5}],
              "verdict": EV.OK}
        Path(self.run_dir, EV.EVIDENCE_FILE).write_text(json.dumps(ev), encoding="utf-8")
        ok, why = EV.check(self.run_dir)
        self.assertFalse(ok)
        self.assertIn("poi_reg.log is missing", why)
        self.assertIn("shot.png is missing", why)

    def test_old_files_with_edited_times_in_the_json(self):
        """real old files, correct hashes, but the json claims they were written inside the run"""
        d = self.good_folder()
        p = os.path.join(d, EV.EVIDENCE_FILE)
        ev = load(p)
        old = self.pid_t0 - 86400
        for f in ev["files"]:
            os.utime(os.path.join(d, f["name"]), (old, old))   # the files are really a day old
        Path(p).write_text(json.dumps(ev), encoding="utf-8")   # json keeps the in-run times
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertTrue(any("write time differs from the record" in w for w in why), why)

    def test_pid_number_reused_by_a_later_process(self):
        d = self.good_folder()
        self.starts[PID] = time.time()                  # pid 9092 is now another, newer process
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertTrue(any("now belongs to a process started" in w for w in why), why)

    def test_verdict_line_is_not_trusted(self):
        d = self.good_folder()
        p = os.path.join(d, EV.EVIDENCE_FILE)
        ev = load(p)
        ev["pid"] = None                                # broken record, but the old OK verdict left in place
        Path(p).write_text(json.dumps(ev), encoding="utf-8")
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertIn("no BO7 pid for this run", why)


class CollectorSession(unittest.TestCase):
    """bw_probe_session watch: every closed session folder gets evidence.json; only its own pid's files count"""

    def setUp(self):
        import bw_probe_session as PS
        self.PS = PS
        self.t = Path(tempfile.mkdtemp(prefix="ev244c_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.poi, self.res = self.t / "poi_reg.log", self.t / "results.json"
        files = (("poi_reg.log", str(self.poi), "poi"), ("probe_results.json", str(self.res), None))
        p = mock.patch.object(PS, "SESSION_FILES", files)
        p.start()
        self.addCleanup(p.stop)
        self.t0 = float(int(time.time()) - 600)
        self.world = World(self)                       # BO7 already closed; the watcher's ledger row proves the start
        EV._ledger_add({"pid": PID, "start": self.t0, "image": self.world.bo7, "seen": self.t0 + 5, "by": "test"})

    def put(self, path, text, t):
        path.write_text(text, encoding="utf-8")
        os.utime(path, (t, t))

    def close(self, pid=PID):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            s = self.PS.Session(pid, self.t0, str(self.t / "sessions"))
            EV.note_gone(pid, self.t0, "test", self.t0 + 300)       # watch_sessions: _ledger_gone(s) before s.close()
            folder = s.close(self.t0 + 300)
        return s, folder

    def test_own_session_is_evidence(self):
        self.put(self.poi, "---- pid %d\nmatch\n" % PID, self.t0 + 100)
        self.put(self.res, "{}", self.t0 + 200)
        s, folder = self.close()
        self.assertEqual(s.evidence, EV.OK)
        self.assertEqual(sorted(json.loads(x).get("name") for x in self.world.ledger_rows() if "sha256" in json.loads(x)),
                         ["poi_reg.log", "probe_results.json"])            # 244d: the watch noted what it copied
        self.assertEqual(load(os.path.join(folder, EV.EVIDENCE_FILE))["pid_proof"], "ledger")
        self.assertEqual(EV.check(folder), (True, []))
        Path(folder, "probe_results.json").write_text('{"forged": 1}', encoding="utf-8")
        self.assertIn("probe_results.json changed after the run (sha256 differs)", EV.check(folder)[1])

    def test_closed_session_without_a_ledger_row(self):
        os.replace(self.world.ledger, self.world.ledger + ".moved")
        self.put(self.poi, "---- pid %d\nmatch\n" % PID, self.t0 + 100)
        self.put(self.res, "{}", self.t0 + 200)
        s, _folder = self.close()
        self.assertTrue(s.evidence.startswith("UNVERIFIED: pid 9092 is not running and no independent record"), s.evidence)

    def test_next_boot_log_and_old_result_are_not_evidence(self):
        self.put(self.poi, "---- pid 3956\nnext boot\n", self.t0 + 100)   # rewritten by another BO7 start
        self.put(self.res, "{}", self.t0 - 3600)                            # an earlier session's result
        s, folder = self.close()
        self.assertTrue(s.evidence.startswith("UNVERIFIED: no log that names pid 9092"), s.evidence)
        self.assertEqual(sorted(os.listdir(folder)), ["evidence.json", "manifest.json"])


class PidProof244b(Base):
    """Claude 8's 244 FAIL: a pid must be PROVEN to be BO7; a screenshot must be an image"""

    def folder(self, pid=PID, start=None, smz=None, crash=None, shot=PNG, ledger=False, noted=None, logs_noted=None,
               t_end=None, poi_mtime=None):
        """a hand-made folder, as a forger would make it: pid log, screenshot, optional SMZ / crash.txt, evidence.json.
        ledger: the tester's 'running' row exists; noted (default = ledger): the tester recorded the screenshot's hash;
        logs_noted (default = ledger): the tester recorded the logs it copied (244d)"""
        d, n = self.t / ("forged_%d" % pid), 1
        while d.exists():
            n += 1
            d = self.t / ("forged_%d_%d" % (pid, n))
        d.mkdir()
        now = time.time()
        start = now - 300 if start is None else start
        (d / "poi_reg.log").write_text("---- pid %d\nmatch\n" % pid, encoding="utf-8")
        if poi_mtime is not None:
            os.utime(d / "poi_reg.log", (poi_mtime, poi_mtime))              # a back-dated write time
        files = [("poi_reg.log", "poi")]
        if ledger:
            self.world.note_running(pid, start)
        if shot is not None:
            (d / "spawn.png").write_bytes(shot)
            files.append(("spawn.png", "shot"))
            if ledger if noted is None else noted:
                EV.note_shot(pid, start, str(d / "spawn.png"), "auto_tester_core")
        if smz is not None:
            (d / "stock_mod_zones.log").write_text(smz, encoding="utf-8")
            files.append(("stock_mod_zones.log", "smz"))
        if crash is not None:
            (d / "crash.txt").write_text(crash, encoding="utf-8")
        if ledger if logs_noted is None else logs_noted:
            EV.note_files(pid, start, str(d), files, "auto_tester_core")
        ok, why = EV.write(str(d), pid, start, now - 200 if t_end is None else start, now + 1 if t_end is None else t_end,
                           files, "forger")
        return str(d), ok, why

    def test_live_pid_of_another_program(self):
        self.starts[4321] = time.time() - 3600
        self.world.images[4321] = r"C:\Windows\explorer.exe"
        d, ok, why = self.folder(4321, start=self.starts[4321] + 0.5)
        self.assertFalse(ok)
        self.assertEqual(why[0], r"pid 4321 is C:\Windows\explorer.exe, not the BO7 exe %s" % self.world.bo7)
        self.assertFalse(EV.check(d)[0])
        self.assertEqual(EV.main(["check", d]), 1)

    def test_cod25_exe_outside_the_bo7_install(self):
        self.starts[4321] = time.time() - 3600
        self.world.images[4321] = str(self.t / "elsewhere" / "cod25-cod.exe")
        _d, ok, why = self.folder(4321, start=self.starts[4321])
        self.assertFalse(ok)
        self.assertIn("not the BO7 exe", why[0])

    def test_claude8_planted_exe_under_the_install(self):
        """244d residual (Claude 8): a renamed program planted as cod25-cod.exe in a subfolder of the install, run, then
        note_live / note_shot / note_files called by hand -> must stay UNVERIFIED (244e: only <root>/cod25-cod.exe)"""
        planted = os.path.join(self.world.game, "kronos", "mods", "x", EV.BO7_EXE)
        start = float(int(time.time()) - 300)
        self.starts[4400], self.world.images[4400] = start, planted
        self.assertEqual(EV.note_live(4400, "forger"), (start, planted))
        self.assertEqual(self.world.ledger_rows(), [])                    # not BO7: nothing goes into the ledger
        d, ok, why = self.folder(4400, start=start, noted=True, logs_noted=True)   # note_shot/note_files by hand
        self.assertEqual(self.world.ledger_rows(), [])
        self.assertFalse(ok)
        self.assertEqual(why[0], "pid 4400 is %s, not the BO7 exe %s" % (planted, self.world.bo7))
        self.assertFalse(EV.check(d)[0])
        self.world.exits[4400] = start + 200                              # ended, still named: still not BO7
        self.assertFalse(EV.check(d)[0])
        for other in (planted, os.path.join(self.world.game, "x", "..", "kronos", EV.BO7_EXE),
                      os.path.join(self.world.game + "_copy", EV.BO7_EXE), os.path.join(self.world.game, "cod25-cod.exe.bak")):
            self.assertFalse(EV.is_bo7_image(other), other)
            EV._ledger_add({"pid": 4404, "start": start, "image": other, "seen": start + 5, "by": "forger"})
        self.assertIsNone(EV._live_row(4404, start))                      # hand-written rows with such images: no proof
        self.assertTrue(EV.is_bo7_image(self.world.bo7))
        self.assertTrue(EV.is_bo7_image(os.path.join(self.world.game, "kronos", "..", EV.BO7_EXE)))
        if os.name == "nt":
            self.assertTrue(EV.is_bo7_image(self.world.bo7.upper()))      # case-insensitive on Windows

    def test_runner_on_a_pid_that_is_not_bo7(self):
        self.world.images[PID] = r"C:\Windows\explorer.exe"
        res = self.runner(LIVE).run()
        self.assertTrue(res.startswith(r"UNVERIFIED: pid 9092 is C:\Windows\explorer.exe, not the BO7 exe"), res)
        self.assertEqual(self.world.ledger_rows(), [])                    # only a real cod25-cod.exe is noted

    def test_running_pid_windows_will_not_name(self):
        """start known, image unknown (an exited process held open): needs an independent record like a closed pid"""
        self.starts[7790] = time.time() - 300
        self.world.images[7790] = None
        _d, ok, why = self.folder(7790, start=self.starts[7790])
        self.assertFalse(ok)
        self.assertIn("is not running and no independent record", why[0])
        self.starts[7794] = time.time() - 300
        self.world.images[7794] = None
        _d, ok, why = self.folder(7794, start=self.starts[7794], ledger=True)
        self.assertEqual((ok, why), (True, []))

    def test_invented_dead_pid_json_start_alone(self):
        d, ok, why = self.folder(7777)                                    # nobody runs 7777; only the json says when
        self.assertFalse(ok)
        self.assertTrue(why[0].startswith("pid 7777 is not running and no independent record gives its start"), why)
        self.assertFalse(EV.check(d)[0])

    def test_dead_pid_ledger_proves_it(self):
        d, ok, why = self.folder(7777, ledger=True)
        self.assertEqual((ok, why), (True, []))
        self.assertEqual(load(os.path.join(d, EV.EVIDENCE_FILE))["pid_proof"], "ledger")
        self.assertEqual(EV.check(d), (True, []))

    def test_ledger_row_of_another_program_does_not_count(self):
        start = time.time() - 300
        EV._ledger_add({"pid": 7777, "start": start, "image": r"C:\Windows\explorer.exe", "seen": start, "by": "x"})
        _d, ok, why = self.folder(7777, start=start)
        self.assertFalse(ok)
        self.assertIn("no independent record", why[0])

    def test_ledger_end_caps_the_record(self):
        start = time.time() - 300
        EV._ledger_add({"pid": 7777, "start": start, "image": self.world.bo7, "seen": start, "by": "x"})
        EV.note_gone(7777, start, "x", t=start + 50)                      # BO7 was seen ending long before t_end
        _d, ok, why = self.folder(7777, start=start, shot=None)
        self.assertFalse(ok)
        self.assertTrue(why[0].startswith("end "), why)

    def live_log(self, kind, text):
        """the LIVE game log at its install path (temp game root)"""
        p = os.path.join(self.world.game, "kronos", *(("Logs", "stock_mod_zones.log") if kind == "smz" else
                                                      ("crash", "crash.txt")))
        Path(p).write_text(text, encoding="utf-8")

    def test_dead_pid_live_game_start_lines(self):
        start = float(int(time.time()) - 300)
        hh = time.strftime("%H:%M:%S", time.localtime(start + 1))
        self.live_log("smz", "%s.959 Stock Mod Zones 4.10 in cod25-cod.exe, pid 7777\n" % hh)
        d, ok, why = self.folder(7777, start=start, shot=None)
        # 244d: the live log proves the pid was BO7, but nothing recorded the folder's content: UNVERIFIED
        self.assertTrue(load(os.path.join(d, EV.EVIDENCE_FILE))["pid_proof"].startswith("live smz start line"))
        self.assertFalse(ok)
        self.assertIn(EV.NOT_NOTED % "poi_reg.log", why)
        day = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(start + 3))
        self.live_log("crash", "---- 2026-12-07 11:56:57 pid 12700\n---- %s pid 7781\nsession start\n" % day)
        d, ok, why = self.folder(7781, start=start, shot=None)
        self.assertTrue(load(os.path.join(d, EV.EVIDENCE_FILE))["pid_proof"].startswith("live crash start line"))
        self.assertFalse(ok)
        self.assertIn(EV.NOT_NOTED % "poi_reg.log", why)
        hh = time.strftime("%H:%M:%S", time.localtime(start - 3600))         # a start line an hour off
        self.live_log("smz", "%s.959 Stock Mod Zones 4.10 in cod25-cod.exe, pid 7785\n" % hh)
        _d, ok, why = self.folder(7785, start=start, shot=None)
        self.assertFalse(ok)
        self.assertIn("no independent record", why[0])

    def test_claude8_third_forgery_start_line_inside_the_folder(self):
        """244b FAIL: invented pid + a fake SMZ start line + a poi log + a noise PNG, all inside the evidence folder"""
        start = float(int(time.time()) - 300)
        hh = time.strftime("%H:%M:%S", time.localtime(start + 1))
        smz = "%s.959 Stock Mod Zones 4.10 (d3dcompiler_47.dll) in cod25-cod.exe, pid 7777\n" % hh
        d, ok, why = self.folder(7777, start=start, smz=smz, crash="---- %s pid 7777\n" % time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(start + 1)), shot=png_bytes(seed=b"noise"))
        self.assertFalse(ok)
        self.assertTrue(why[0].startswith("pid 7777 is not running and no independent record"), why)
        self.assertIn("files in the evidence folder never count", why[0])
        self.assertIn("spawn.png was not recorded in the pid ledger by the tester when it was taken", why)
        self.assertFalse(EV.check(d)[0])
        self.assertEqual(EV.main(["check", d]), 1)

    def test_claude8_fourth_forgery_real_dead_pid_and_a_fresh_log(self):
        """244c FAIL: the REAL ended BO7 pid 3956 (Windows still gives its start and exit, no image; the live SMZ log
        has its start line), t_end = now and a poi_reg.log + result.json written now, no ledger, no screenshot"""
        start = float(int(time.time()) - 3600)
        self.starts[3956], self.world.images[3956], self.world.exits[3956] = start, None, start + 392
        hh = time.strftime("%H:%M:%S", time.localtime(start + 1))
        self.live_log("smz", "%s.959 Stock Mod Zones 4.10 in cod25-cod.exe, pid 3956\n" % hh)
        d, ok, why = self.folder(3956, start=start, shot=None, t_end=time.time())
        self.assertFalse(ok)
        self.assertTrue(why[0].startswith("end ") and "is after Windows saw pid 3956 end at" in why[0], why)
        self.assertFalse(EV.check(d)[0])
        # inside the real run, with a back-dated write time: the log was still not recorded by the tester
        d, ok, why = self.folder(3956, start=start, shot=None, t_end=start + 390, poi_mtime=start + 200)
        self.assertFalse(ok)
        self.assertEqual(why, [EV.NOT_NOTED % "poi_reg.log", "no log that names pid 3956 from its own run",
                               "no screenshot, result or pid log written during this run"])
        self.assertFalse(EV.check(d)[0])

    def test_ended_run_with_ledger_end_bounds(self):
        """the ledger proves the start; the end is Windows' exit time, else the gone row, else the ledger's last row"""
        start = float(int(time.time()) - 300)
        self.starts[7801], self.world.images[7801], self.world.exits[7801] = start, None, start + 100
        _d, ok, why = self.folder(7801, start=start, ledger=True, shot=None, t_end=start + 120, poi_mtime=start + 50)
        self.assertEqual((ok, why), (True, []))                           # noticed 20 s after the exit: fine
        _d, ok, why = self.folder(7801, start=start, ledger=True, shot=None, t_end=start + 200, poi_mtime=start + 50)
        self.assertFalse(ok)
        self.assertIn("is after Windows saw pid 7801 end at", why[0])
        self.world.note_running(7805, start)                              # seen start + 5, no gone row, not known
        _d, ok, why = self.folder(7805, start=start, shot=None, logs_noted=False, t_end=start + 200,
                                  poi_mtime=start + 50)
        self.assertFalse(ok)
        self.assertIn("is after the ledger (last seen) saw pid 7805 end at", why[0])

    def test_log_noted_for_this_run_then_edited(self):
        d, ok, why = self.folder(7777, ledger=True, shot=None)
        self.assertEqual((ok, why), (True, []))
        p = os.path.join(d, "poi_reg.log")
        mt = os.path.getmtime(p)
        Path(p).write_text("---- pid 7777\nmatch\nwave 30 PASS\n", encoding="utf-8")
        os.utime(p, (mt, mt))
        ev = load(os.path.join(d, EV.EVIDENCE_FILE))                    # the forger also fixes the json's hash
        ev["files"][0]["sha256"] = EV.sha256(p)
        Path(d, EV.EVIDENCE_FILE).write_text(json.dumps(ev), encoding="utf-8")
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertIn(EV.NOT_NOTED % "poi_reg.log", why)

    def test_noise_png_of_game_size_needs_the_ledger_hash(self):
        """a 1280x720 PNG of noise on a PROVEN run: still not a screenshot unless the tester recorded it"""
        _d, ok, why = self.folder(7777, ledger=True, noted=False, shot=png_bytes(seed=b"noise"))
        self.assertFalse(ok)
        self.assertEqual(why, ["spawn.png was not recorded in the pid ledger by the tester when it was taken"])

    def test_shot_hash_noted_for_another_run_does_not_count(self):
        start = time.time() - 300
        self.world.note_running(7777, start)
        EV._ledger_add({"pid": 7777, "start": start, "shot_sha256": EV.hashlib.sha256(PNG).hexdigest(),
                        "seen": start + 1, "by": "x"})                      # noted before this run started
        _d, ok, why = self.folder(7777, start=start, ledger=False, noted=False)
        self.assertFalse(ok)
        self.assertIn("spawn.png was not recorded in the pid ledger by the tester when it was taken", why)

    def test_ledger_row_times_outside_its_run(self):
        start = time.time() - 300
        self.world.note_running(7777, start, seen=start - 3600)            # "seen" before the process started
        _d, ok, why = self.folder(7777, start=start, shot=None)
        self.assertFalse(ok)
        self.assertIn("no independent record", why[0])
        self.world.note_running(7781, start, seen=time.time() + 3600)      # "seen" after the ledger was last written
        _d, ok, why = self.folder(7781, start=start, shot=None)
        self.assertFalse(ok)
        self.assertIn("no independent record", why[0])
        self.world.note_running(7785, start, seen=start + 100)
        EV._ledger_add({"pid": 7785, "start": start, "gone": start + 50, "by": "x"})   # seen after the ledger's own end
        _d, ok, why = self.folder(7785, start=start, shot=None)
        self.assertFalse(ok)
        self.assertIn("no independent record", why[0])

    def test_run_proven_by_ledger_after_bo7_closed(self):
        r = self.runner(LIVE)                    # launch / focus noted the running cod25-cod.exe in the ledger
        self.starts.clear()                      # then BO7 closed: Windows no longer knows pid 9092
        self.assertEqual(r.run(), "PASS")
        ev = load(os.path.join(self.run_dir, EV.EVIDENCE_FILE))
        self.assertEqual(ev["pid_proof"], "ledger")
        self.assertEqual([f["in_ledger"] for f in ev["files"] if f["kind"] == "shot"], [True])   # noted at capture

    def test_fake_screenshots(self):
        for i, (name, data, why_part) in enumerate((("text", b"png", "not a PNG or JPEG image"),
                                                    ("tiny", png_bytes(16, 16), "smaller than a screenshot"),
                                                    ("headonly", PNG[:600], "smaller than a screenshot"))):
            self.starts[5000 + 4 * i] = time.time() - 600
            d, ok, why = self.folder(5000 + 4 * i, start=self.starts[5000 + 4 * i], shot=data)
            self.assertFalse(ok, name)
            self.assertTrue(any(w.startswith("spawn.png is not a real screenshot: ") and why_part in w for w in why),
                            (name, why))
            self.assertFalse(EV.check(d)[0], name)

    def test_json_claiming_the_image_is_fine_is_not_trusted(self):
        self.starts[5100] = time.time() - 600
        d, ok, _why = self.folder(5100, start=self.starts[5100], shot=b"not a picture")
        self.assertFalse(ok)
        p = os.path.join(d, EV.EVIDENCE_FILE)
        ev = load(p)
        for f in ev["files"]:
            f["image_ok"], f["image"] = True, "png 1920x1080"
        Path(p).write_text(json.dumps(ev), encoding="utf-8")
        ok, why = EV.check(d)
        self.assertFalse(ok)
        self.assertIn("spawn.png is not a real screenshot: not a PNG or JPEG image", why)

    def test_jpeg_screenshot(self):
        sof = b"\xff\xc0\x00\x11\x08" + (1080).to_bytes(2, "big") + (1920).to_bytes(2, "big") + b"\x03" + b"\x00" * 9
        jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + sof + b"\x00" * 9000
        path = self.t / "x.jpg"
        path.write_bytes(jpg)
        self.assertEqual(EV.image_info(str(path)), (True, "jpeg 1920x1080"))


class RealWindows(unittest.TestCase):
    """Claude 8's two forgeries against REAL Windows (read-only queries): explorer.exe's real pid and real start, and a
    pid no process has. The ledger and the game root are temp, so nothing real is written or read besides the queries."""

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="ev244r_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        for name, val in (("LEDGER", str(self.t / "ledger.jsonl")), ("GAME_ROOT", str(self.t / "cod25"))):
            p = mock.patch.object(EV, name, val)
            p.start()
            self.addCleanup(p.stop)

    def forge(self, pid, start):
        d = self.t / str(pid)
        d.mkdir()
        (d / "poi_reg.log").write_text("---- pid %d\nmatch\n" % pid, encoding="utf-8")
        (d / "spawn.png").write_bytes(PNG)
        now = time.time()
        ok, why = EV.write(str(d), pid, start, now - 200, now + 1, [("poi_reg.log", "poi"), ("spawn.png", "shot")], "forger")
        return str(d), ok, why

    def test_explorer_real_pid_and_start(self):
        import subprocess
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq explorer.exe", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=20).stdout
        pids = [int(x) for x in __import__("re").findall(r'"explorer\.exe","(\d+)"', out, 2)]
        start = EV.proc_start_time(pids[0]) if pids else None
        if start is None:
            self.skipTest("no explorer.exe whose start Windows gives")
        d, ok, why = self.forge(pids[0], start)
        self.assertFalse(ok)
        self.assertIn("explorer.exe, not the BO7 exe", why[0])
        self.assertFalse(EV.check(d)[0])

    def test_invented_dead_pid(self):
        pid = next((p for p in range(4_000_000, 4_004_000, 4) if EV.proc_start_time(p) is None), None)
        if pid is None:
            self.skipTest("no unused pid found")
        d, ok, why = self.forge(pid, time.time() - 300)
        self.assertFalse(ok)
        self.assertIn("is not running and no independent record", why[0])
        self.assertFalse(EV.check(d)[0])


class Judge(unittest.TestCase):
    """rules 1-4 on records only"""
    T = 1_800_000_000.0

    def ev(self, files, **kw):
        d = {"pid": PID, "pid_start": self.T, "run_start": self.T + 100, "t_end": self.T + 200, "files": files}
        d.update(kw)
        return d

    def test_good(self):
        self.assertEqual(EV.judge(self.ev([{"name": "p", "kind": "poi", "log_pid": PID, "mtime": self.T + 150,
                                             "in_ledger": True}])), [])

    def test_log_or_result_not_in_the_ledger(self):
        why = EV.judge(self.ev([{"name": "p", "kind": "poi", "log_pid": PID, "mtime": self.T + 150},
                                {"name": "r.json", "kind": "result", "mtime": self.T + 150}]))
        self.assertEqual(why, [EV.NOT_NOTED % "p", EV.NOT_NOTED % "r.json", "no log that names pid 9092 from its own run",
                               "no screenshot, result or pid log written during this run"])

    def test_shot_from_a_previous_run_of_the_same_game(self):
        why = EV.judge(self.ev([{"name": "p", "kind": "poi", "log_pid": PID, "mtime": self.T + 50},
                                {"name": "s.png", "kind": "shot", "mtime": self.T + 60, "image_ok": True,
                                 "in_ledger": True}]))
        self.assertIn("no screenshot, result or pid log written during this run", why)
        self.assertTrue(any(w.startswith("s.png is stale") for w in why), why)

    def test_log_without_a_pid_line_does_not_count(self):
        why = EV.judge(self.ev([{"name": "p", "kind": "poi", "log_pid": None, "mtime": self.T + 150},
                                {"name": "s.png", "kind": "shot", "mtime": self.T + 150, "image_ok": True,
                                 "in_ledger": True}]))
        self.assertEqual(why, ["no log that names pid 9092 from its own run"])

    def test_end_before_start(self):
        self.assertEqual(EV.judge(self.ev([], t_end=self.T - 100)), ["no valid end time for BO7 pid 9092"])

    def test_end_after_the_record_was_written(self):
        why = EV.judge(self.ev([], written=self.T + 150))
        self.assertTrue(why[0].startswith("end time "), why)

    def test_unchecked_shot_does_not_count(self):
        why = EV.judge(self.ev([{"name": "p", "kind": "poi", "log_pid": PID, "mtime": self.T + 50},
                                {"name": "s.png", "kind": "shot", "mtime": self.T + 150}]))
        self.assertIn("s.png is not a real screenshot: not checked", why)


if __name__ == "__main__":
    unittest.main()
