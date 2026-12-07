# owner: Claude 4 (TESTER-PREFLIGHT-170, 2026-12-07)
"""Run G (12-07) waited ~12 min at the idle gate, then failed at step 1: the Kronos launcher was not admin. The preflight
stops such a run at once, BEFORE the input gate, with one plain line. It never elevates and the idle gate is unchanged.
No game, no input: every live reading is replaced. Run from tools: py -3.12 -m unittest tests.test_tester_preflight_170"""
import inspect
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_tester_core as C  # noqa: E402

LAUNCH = {"name": "pf", "steps": [{"type": "launch"}, {"type": "wait", "seconds": 1}]}
NO_LAUNCH = {"name": "pf", "steps": [{"type": "wait", "seconds": 1}]}


class Rules(unittest.TestCase):
    def pf(self, sc, elevated=True, game=False, launcher=False, problems=()):
        return C.preflight_problems(sc, elevated, game, launcher, list(problems))

    def test_all_good(self):
        self.assertEqual(self.pf(LAUNCH), [])

    def test_not_admin_says_the_cmd_and_never_offers_to_elevate(self):
        out = self.pf(LAUNCH, elevated=False)
        self.assertEqual(len(out), 1)
        self.assertIn("Start 'Start Auto Tester (admin).cmd' and approve the Windows prompt", out[0])
        low = out[0].lower()
        for bad in ("runas", "shellexecute", "i will elevate", "elevating now"):
            self.assertNotIn(bad, low)

    def test_bo7_running_always_refuses(self):
        self.assertIn("BO7 is already running", self.pf(LAUNCH, game=True)[0])
        self.assertIn("BO7 is already running", " ".join(self.pf(LAUNCH, game=True, launcher=[True])))

    # 170b (Claude 1): an open launcher is fine only if the tester AND the launcher are elevated; unknown = refuse
    def test_elevated_tester_and_admin_launcher_go_on(self):
        self.assertEqual(self.pf(LAUNCH, launcher=[True]), [])

    def test_elevated_tester_and_non_admin_launcher_refuse(self):
        out = self.pf(LAUNCH, launcher=[False])
        self.assertEqual(len(out), 1)
        self.assertIn("is not admin", out[0])
        self.assertIn("Close the Kronos launcher, or start it as admin, then retry", out[0])

    def test_launcher_elevation_unknown_refuses(self):
        out = self.pf(LAUNCH, launcher=[None])
        self.assertIn("could not be checked", out[0])
        self.assertIn("Close the Kronos launcher, or start it as admin, then retry", out[0])
        self.assertTrue(self.pf(LAUNCH, launcher=True))          # old bool form = open, unknown -> refuse
        self.assertTrue(self.pf(LAUNCH, launcher=[True, None]))  # every open launcher must be admin

    def test_non_elevated_tester_gets_the_admin_line(self):
        out = self.pf(LAUNCH, elevated=False, launcher=[True])
        self.assertEqual(len(out), 1)
        self.assertIn("Start Auto Tester (admin).cmd", out[0])

    def test_launch_in_finally_or_pack_test_counts(self):
        self.assertTrue(self.pf({"steps": [], "finally": [{"type": "launch"}]}, elevated=False))
        self.assertTrue(self.pf({"steps": [{"type": "pack_test"}]}, elevated=False))

    def test_no_launch_needs_no_admin_and_ignores_running_game(self):
        self.assertEqual(self.pf(NO_LAUNCH, elevated=False, game=True, launcher=True), [])

    def test_invalid_script(self):
        out = self.pf(NO_LAUNCH, problems=["step 1: unknown type 'jump'"])
        self.assertIn("problem", out[0])
        self.assertIn("unknown type", out[0])

    def test_validates_when_not_given(self):
        self.assertTrue(C.preflight_problems({"steps": [{"type": "nope"}]}, True, False, False))

    def test_core_never_elevates(self):
        src = inspect.getsource(C).lower()
        for bad in ("runas", "shellexecutew", "shellexecuteex"):
            self.assertNotIn(bad, src)


class InRunner(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="pf170_")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.gate_calls = []
        for name, val in (("IS_WIN", True), ("game_pids", lambda: []), ("launcher_pids", lambda: []),
                          ("pid_elevated", lambda pid: False), ("owner_session_reason", lambda *a, **k: None),
                          ("live_auth_reason", lambda *a, **k: None)):
            p = mock.patch.object(C, name, val)
            p.start()
            self.addCleanup(p.stop)

    def runner(self, sc, **kw):
        r = C.Runner(sc, folder=self.t, report=False, launch_authorized=True, **kw)
        r.safety.wait_input_ok = lambda *a, **k: self.gate_calls.append(1)
        r.safety.check_security = lambda *a, **k: None
        r.safety.watch_esc = lambda *a, **k: False
        r._one = lambda *a, **k: True
        return r

    def test_stops_before_the_input_gate(self):
        r = self.runner(LAUNCH)
        self.assertEqual(r.run(), "STOPPED")
        self.assertEqual(self.gate_calls, [])           # never waited at the idle gate
        self.assertIn("PREFLIGHT", r.records[0]["detail"])
        self.assertIn("admin", r.records[0]["detail"])

    def test_ok_then_the_gate_still_runs(self):
        with mock.patch.object(C, "pid_elevated", lambda pid: True):
            r = self.runner(LAUNCH)
            self.assertNotEqual(r.run(), "STOPPED")
        self.assertEqual(self.gate_calls, [1])          # the input gate is still there, unchanged

    def test_dry_run_and_sub_runs_skip_it(self):
        self.assertNotEqual(self.runner(LAUNCH, dry=True).run(), "STOPPED")
        sub = self.runner(LAUNCH, safety=C.Safety())   # pack_test click sub-run shares its parent's Safety
        sub.safety.wait_input_ok = lambda *a, **k: None
        sub.safety.check_security = lambda *a, **k: None
        sub.safety.watch_esc = lambda *a, **k: False
        self.assertNotEqual(sub.run(), "STOPPED")

    def test_open_admin_launcher_passes_in_the_runner(self):
        with mock.patch.object(C, "pid_elevated", lambda pid: True), mock.patch.object(C, "launcher_pids", lambda: [4242]):
            self.assertNotEqual(self.runner(LAUNCH).run(), "STOPPED")
        with mock.patch.object(C, "pid_elevated", lambda pid: None if pid == 4242 else True),                 mock.patch.object(C, "launcher_pids", lambda: [4242]):
            r = self.runner(LAUNCH)
            self.assertEqual(r.run(), "STOPPED")
            self.assertIn("then retry", r.records[0]["detail"])

    def test_gate_code_unchanged(self):
        self.assertIn('need = float(cfg.get("idle_seconds", 120) or 0)', inspect.getsource(C.input_gate))
        self.assertEqual(C.DEFAULT_CFG["idle_seconds"] if hasattr(C, "DEFAULT_CFG") else 120, 120)


if __name__ == "__main__":
    unittest.main()
